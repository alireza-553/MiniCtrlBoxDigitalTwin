"""Task synchronization, instrumentation and timers for the desktop C++ adapter."""

SERVICES = r'''
inline size_t xPortGetFreeHeapSize(){
 std::lock_guard<std::mutex> lock(twinTasks::scheduler.mutex);
 return twinTasks::scheduler.freeHeap();
}
inline void* pvPortMalloc(size_t n){
 using namespace twinTasks;
 std::lock_guard<std::mutex> lock(scheduler.mutex);
 if(!n || n>scheduler.freeHeap())return nullptr;
 auto* p=static_cast<std::max_align_t*>(std::malloc(sizeof(std::max_align_t)+n));
 if(!p)return nullptr;
 std::memcpy(p,&n,sizeof n);
 scheduler.allocated+=n;
 return p+1;
}
inline void vPortFree(void* ptr){
 if(!ptr)return;
 std::lock_guard<std::mutex> lock(twinTasks::scheduler.mutex);
 auto* p=static_cast<std::max_align_t*>(ptr)-1;
 size_t n;
 std::memcpy(&n,p,sizeof n);
 twinTasks::scheduler.allocated-=n;
 std::free(p);
}
inline unsigned uxTaskGetStackHighWaterMark(TaskHandle_t task){
 using namespace twinTasks;
 std::lock_guard<std::mutex> lock(scheduler.mutex);
 if(!task)task=current;
 if(task==current)task->sampleStack();
 return task->stackBytes>task->peak ? unsigned(task->stackBytes-task->peak) : 0;
}

using EventGroupHandle_t=SemaphoreHandle_t;
using EventBits_t=uint32_t;
inline EventGroupHandle_t xEventGroupCreate(){
 return twinTasks::create(twinTasks::Resource::Events,1,0,0);
}
inline void vEventGroupDelete(EventGroupHandle_t group){vQueueDelete(group);}
inline EventBits_t xEventGroupGetBits(EventGroupHandle_t group){return group->count;}
inline EventBits_t xEventGroupClearBits(EventGroupHandle_t group,EventBits_t bits){
 std::lock_guard<std::mutex> lock(twinTasks::scheduler.mutex);
 unsigned before=group->count;
 group->count&=~bits;
 return before;
}
inline bool twinMatches(unsigned value,unsigned mask,bool all){
 return all ? (value&mask)==mask : (value&mask)!=0;
}
inline EventBits_t xEventGroupSetBits(EventGroupHandle_t group,EventBits_t bits){
 using namespace twinTasks;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 scheduler.expire(Clock::now());
 group->count|=bits;
 // All waiters observe the same value before clear-on-exit takes effect.
 unsigned clear=0;
 for(auto* t:scheduler.waiting){
  if(t->resource!=group || !twinMatches(group->count,t->mask,t->all))continue;
  t->matched=group->count;
  if(t->clear)clear|=t->mask;
  t->resource=nullptr;
  t->readyAt=Clock::now();
 }
 group->count&=~clear;
 const auto result=group->count;
 scheduler.changed.notify_all();
 lock.unlock();
 checkpoint();
 return result;
}
inline EventBits_t xEventGroupWaitBits(EventGroupHandle_t group,EventBits_t mask,int clear,int all,TickType_t ticks){
 using namespace twinTasks;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 unsigned before=group->count;
 if(twinMatches(before,mask,all)){
  if(clear)group->count&=~mask;
  return before;
 }
 if(!ticks)return before;
 auto& list=scheduler.resources;
 auto hold=*std::find_if(list.begin(),list.end(),[group](auto& p){return p.get()==group;});
 current->resource=group;
 current->mask=mask;
 current->all=all;
 current->clear=clear;
 current->matched=0;
 scheduler.park(*current,ticks==portMAX_DELAY ? Clock::time_point::max() :
                Clock::now()+std::chrono::milliseconds(ticks),lock);
 return current->matched ? current->matched : (hold->deleted ? 0 : hold->count);
}

enum eNotifyAction {eNoAction,eSetBits,eIncrement,eSetValueWithOverwrite,eSetValueWithoutOverwrite};
inline int xTaskNotify(TaskHandle_t task,uint32_t value,eNotifyAction action){
 using namespace twinTasks;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 if(!task || task->ended)return pdFAIL;
 switch(action){
  case eNoAction: break;
  case eSetBits: task->notification|=value;break;
  case eIncrement: ++task->notification;break;
  case eSetValueWithoutOverwrite:
   if(task->pending)return pdFAIL;
   [[fallthrough]];
  case eSetValueWithOverwrite: task->notification=value;break;
 }
 task->pending=true;
 if(task->notifying){
  task->notifying=false;
  task->readyAt=Clock::now();
  scheduler.changed.notify_all();
 }
 lock.unlock();
 checkpoint();
 return pdPASS;
}
inline int xTaskNotifyGive(TaskHandle_t task){return xTaskNotify(task,0,eIncrement);}
inline void vTaskNotifyGiveFromISR(TaskHandle_t t,BaseType_t* wake){
 bool higher=t && t->notifying && t->priority>twinTasks::current->priority;
 if(higher && wake)*wake=pdTRUE;
 xTaskNotifyGive(t);
}
inline void portYIELD_FROM_ISR(){twinTasks::checkpoint();}
inline void twinWaitNotify(TickType_t ticks,std::unique_lock<std::mutex>& lock){
 using namespace twinTasks;
 if(!ticks)return;
 current->notifying=true;
 scheduler.park(*current,ticks==portMAX_DELAY ? Clock::time_point::max() :
                Clock::now()+std::chrono::milliseconds(ticks),lock);
 current->notifying=false;
}
inline uint32_t ulTaskNotifyTake(int clear,TickType_t ticks){
 using namespace twinTasks;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 if(!current->notification)twinWaitNotify(ticks,lock);
 unsigned result=current->notification;
 if(result)current->notification=clear ? 0 : result-1;
 current->pending=false;
 return result;
}
inline int xTaskNotifyWait(uint32_t entry,uint32_t exitMask,uint32_t* value,TickType_t ticks){
 using namespace twinTasks;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 if(!current->pending){
  current->notification&=~entry;
  twinWaitNotify(ticks,lock);
 }
 if(value)*value=current->notification;
 if(!current->pending)return pdFALSE;
 current->notification&=~exitMask;
 current->pending=false;
 return pdTRUE;
}

// Both timer APIs share one service task. Callbacks run serially with user
// code, never on a host timer thread touching the peripheral buffers.
struct TwinTimer;
using TimerHandle_t=TwinTimer*;
using hw_timer_t=TwinTimer;
using TimerCallbackFunction_t=void (*)(TimerHandle_t);
struct TwinTimer {
 uint64_t period;
 bool repeat;
 void* id;
 TimerCallbackFunction_t callback;
 void (*interrupt)()=nullptr;
 unsigned frequency=1000000;
 bool active=false;
 twinTasks::Clock::time_point next{};
};
namespace twinTasks {
inline std::vector<std::shared_ptr<TwinTimer>> timers;
inline TaskHandle_t service=nullptr;
inline void timerLoop(void*){
 for(;;){
  std::unique_lock<std::mutex> lock(scheduler.mutex);
  std::shared_ptr<TwinTimer> due;
  for(auto& t:timers)if(t->active && (!due || t->next<due->next))due=t;
  auto now=Clock::now();
  if(!due || due->next>now){
   scheduler.park(*current,due ? due->next : Clock::time_point::max(),lock);
   continue;
  }
  due->active=due->repeat;
  due->next=now+std::chrono::microseconds(due->period);
  lock.unlock();
  if(due->interrupt)due->interrupt();
  else if(due->callback)due->callback(due.get());
 }
}
}
inline TimerHandle_t xTimerCreate(const char*,TickType_t ms,int repeat,void* id,TimerCallbackFunction_t callback){
 if(!ms)return nullptr;
 auto t=std::make_shared<TwinTimer>(TwinTimer{uint64_t(ms)*1000,repeat!=0,id,callback});
 twinTasks::timers.push_back(t);
 return t.get();
}
inline void* pvTimerGetTimerID(TimerHandle_t t){return t->id;}
inline int xTimerIsTimerActive(TimerHandle_t t){return t && t->active;}
inline int xTimerStart(TimerHandle_t t,TickType_t){
 using namespace twinTasks;
 if(!t || !t->period)return pdFAIL;
 t->active=true;
 t->next=Clock::now()+std::chrono::microseconds(t->period);
 if(!service){
  if(xTaskCreate(timerLoop,"Timerdienst",4096,nullptr,24,&service))return pdPASS;
  t->active=false;
  return pdFAIL;
 }
 if(current!=service){
  std::unique_lock<std::mutex> lock(scheduler.mutex);
  service->readyAt=Clock::now();
  scheduler.changed.notify_all();
  lock.unlock();
  checkpoint();
 }
 return pdPASS;
}
inline int xTimerStop(TimerHandle_t t,TickType_t){if(!t)return pdFAIL;t->active=false;return pdPASS;}
inline int xTimerReset(TimerHandle_t t,TickType_t wait){return xTimerStart(t,wait);}
inline int xTimerChangePeriod(TimerHandle_t t,TickType_t ms,TickType_t wait){
 if(!t || !ms)return pdFAIL;
 t->period=uint64_t(ms)*1000;
 return xTimerStart(t,wait);
}
inline int xTimerDelete(TimerHandle_t t,TickType_t){
 auto& list=twinTasks::timers;
 auto it=std::find_if(list.begin(),list.end(),[t](auto& p){return p.get()==t;});
 if(it==list.end())return pdFAIL;
 list.erase(it);
 return pdPASS;
}
inline hw_timer_t* timerBegin(unsigned frequency){
 if(!frequency)return nullptr;
 auto t=xTimerCreate("",1,0,nullptr,nullptr);
 t->frequency=frequency;
 return t;
}
inline hw_timer_t* timerBegin(unsigned,unsigned divider,bool){return divider ? timerBegin(80000000/divider) : nullptr;}
inline void timerAttachInterrupt(hw_timer_t* t,void (*fn)(),bool=true){t->interrupt=fn;}
inline void timerDetachInterrupt(hw_timer_t* t){t->interrupt=nullptr;}
inline void timerAlarmWrite(hw_timer_t* t,uint64_t ticks,bool repeat){
 t->period=ticks*1000000/t->frequency;
 t->repeat=repeat;
}
inline void timerAlarmEnable(hw_timer_t* t){xTimerStart(t,0);}
inline void timerAlarmDisable(hw_timer_t* t){xTimerStop(t,0);}
inline void timerAlarm(hw_timer_t* t,uint64_t ticks,bool repeat,uint64_t){
 timerAlarmWrite(t,ticks,repeat);
 timerAlarmEnable(t);
}
inline void timerEnd(hw_timer_t* t){xTimerDelete(t,0);}

#define IRAM_ATTR
constexpr int RISING=1,FALLING=2,CHANGE=3;
inline int digitalPinToInterrupt(int pin){return pin;}
struct TwinEdge {void (*fn)();int mode;};
inline std::array<TwinEdge,32> twinEdges{};
inline void attachInterrupt(int pin,void (*fn)(),int mode){
 if(pin>=0 && pin<32)twinEdges[pin]={fn,mode};
}
inline void detachInterrupt(int pin){attachInterrupt(pin,nullptr,0);}
inline void twinEdge(int pin,bool high){
 auto edge=twinEdges[pin];
 if(edge.fn && (edge.mode==CHANGE || edge.mode==(high ? RISING : FALLING)))edge.fn();
}
'''
