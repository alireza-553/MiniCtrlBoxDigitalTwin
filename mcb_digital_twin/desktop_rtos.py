"""FreeRTOS subset for the single-core desktop runner, included by Arduino.h."""

RTOS = r'''
#include <cstring>
#include <limits>
using TickType_t=unsigned;
using BaseType_t=int;
using UBaseType_t=unsigned;
using TaskFunction_t=void (*)(void*);
constexpr BaseType_t pdPASS=1, pdFAIL=0, pdTRUE=1, pdFALSE=0;
constexpr TickType_t portMAX_DELAY=std::numeric_limits<TickType_t>::max();
constexpr unsigned portTICK_PERIOD_MS=1;
#define pdMS_TO_TICKS(ms) (ms)

namespace twinTasks {
using Clock = std::chrono::steady_clock;
struct Task;
struct Resource {
 enum Kind { Mutex, Binary, Counting, Queue, Events } kind;
 unsigned id, capacity, width, count;
 Task* owner=nullptr;
 std::deque<std::vector<unsigned char>> messages;
 bool deleted=false;
 std::string name() const {
  const char* labels[]={"Mutex","Binary","Counting","Queue","Event Group"};
  return std::string(labels[kind])+" #"+std::to_string(id);
 }
};
struct Task {
 unsigned base;
 std::string name;
 unsigned priority=base, id=0;
 Clock::time_point readyAt{};
 Resource* resource=nullptr;
 bool sending=false, suspended=false, ended=false;
 unsigned mask=0, matched=0, notification=0;
 bool all=false, clear=false, pending=false, notifying=false;
 unsigned stackBytes=8192;
 uintptr_t stackOrigin=0, peak=0;
 void sampleStack(){
  char local;
  const auto addr=reinterpret_cast<uintptr_t>(&local);
  if(stackOrigin)peak=std::max(peak,addr>stackOrigin?addr-stackOrigin:stackOrigin-addr);
  else stackOrigin=addr;
 }
 Task* owner() const { return resource ? resource->owner : nullptr; }
 bool cycle() const {
  // A finite timeout breaks a wait cycle. Only flag members of a closed ring.
  auto step=[](const Task* t)->const Task* {
   return t && t->readyAt==Clock::time_point::max() ? t->owner() : nullptr;
  };
  auto slow=step(this), fast=step(step(this));
  while(slow && fast && slow!=fast){slow=step(slow);fast=step(step(fast));}
  return slow==this;
 }
};
struct Dispatch {
 unsigned id, priority;
 std::string name;
 std::int64_t startUs, endUs=-1;
 std::string interruptedBy;
};
struct Deleted {};
inline thread_local Task* current=nullptr;
inline void (*heartbeat)()=nullptr;

// Only the selected host thread may execute user code. Waiting threads retain
// their stacks. All scheduler and resource transitions hold the same lock.
struct Scheduler {
 std::mutex mutex;
 std::condition_variable changed;
 std::vector<Task*> waiting;
 std::vector<std::shared_ptr<Task>> tasks;
 std::vector<std::shared_ptr<Resource>> resources;
 Task* running=nullptr;
 Task* yielding=nullptr;
 unsigned lastTaskId=0, lastResourceId=0;
 std::deque<Dispatch> trace;
 std::int64_t traceStartUs=0;
 const Clock::time_point epoch=Clock::now();
 Clock::time_point lastReport=epoch;
 Clock::time_point sliceStart=epoch;
 static constexpr size_t heapSize=320*1024;
 size_t allocated=0;
 size_t heapUsed() const {
  size_t used=allocated;
  for(auto& t:tasks)if(!t->ended)used+=t->stackBytes;
  for(auto& r:resources)used+=size_t(r->capacity)*r->width;
  return used;
 }
 size_t freeHeap() const {return heapSize-std::min(heapSize,heapUsed());}
 std::int64_t elapsedUs(Clock::time_point time) const {
  return std::chrono::duration_cast<std::chrono::microseconds>(time-epoch).count();
 }
 void finishDispatch(Clock::time_point now) {
  if(!trace.empty() && trace.back().endUs<0)trace.back().endUs=elapsedUs(now);
  running=nullptr;
 }
 void inherit() {
  // Start from base priorities so timeouts and releases undo donations.
  for(auto& task:tasks)task->priority=task->base;
  bool again;
  do {
   again=false;
   for(auto* task:waiting){
    auto* owner=task->owner();
    if(owner && owner->priority<task->priority){
     owner->priority=task->priority;
     again=true;
    }
   }
  } while(again);
 }
 void expire(Clock::time_point now){
  bool dirty=false;
  for(auto* task:waiting)if(task->resource && task->readyAt<=now){
   task->resource=nullptr;
   dirty=true;
  }
  if(dirty)inherit();
 }
 void wake(Resource& resource,bool sending=false){
  Task* best=nullptr;
  for(auto* task:waiting)
   if(task->resource==&resource && task->sending==sending &&
      (!best || task->priority>best->priority))best=task;
  if(best){
   best->resource=nullptr;
   best->readyAt=Clock::now();
   inherit();
   changed.notify_all();
  }
 }
 void awaitTurn(Task& task,std::unique_lock<std::mutex>& lock){
  for(;;){
   if(task.ended && task.id)throw Deleted{};
   const auto now=Clock::now();
   expire(now);
   Task* next=nullptr;
   auto wakeAt=Clock::time_point::max();
   if(!running){
    for(auto* candidate:waiting){
     if(candidate->suspended || candidate->ended)continue;
     if(candidate->readyAt>now)wakeAt=std::min(wakeAt,candidate->readyAt);
     else if(!next || candidate->priority>next->priority)next=candidate;
    }
    if(next==&task){
     waiting.erase(std::find(waiting.begin(),waiting.end(),next));
     running=next;
     sliceStart=now;
     task.sampleStack();
     if(lastTaskId){
      const auto time=elapsedUs(now);
      if(trace.empty())traceStartUs=time;
      if(yielding==next && !trace.empty() && trace.back().id==next->id
         && trace.back().priority==next->priority && trace.back().interruptedBy.empty()
         && time-trace.back().endUs<=50)trace.back().endUs=-1;
      else {
       trace.push_back({next->id,next->priority,next->name,time,-1,{}});
       if(trace.size()>256){traceStartUs=trace.front().endUs;trace.pop_front();}
      }
     }
     yielding=nullptr;
     return;
    }
   }
   // The protocol thread can itself wait on a mutex. Keep its browser
   // connection alive without reading another thread's peripheral buffers.
   if(!task.id && heartbeat){
    if(now-lastReport>=std::chrono::milliseconds(100)){heartbeat();lastReport=now;}
    wakeAt=std::min(wakeAt,lastReport+std::chrono::milliseconds(100));
   }
   if(wakeAt==Clock::time_point::max())changed.wait(lock);
   else changed.wait_until(lock,wakeAt);
  }
 }
 void acquire(Task& task){
  std::unique_lock<std::mutex> lock(mutex);
  task.readyAt=Clock::now();
  waiting.push_back(&task);
  changed.notify_all();
  awaitTurn(task,lock);
 }
 void release(){
  std::lock_guard<std::mutex> lock(mutex);
  yielding=nullptr;
  finishDispatch(Clock::now());
  changed.notify_all();
 }
 void park(Task& task,Clock::time_point until,std::unique_lock<std::mutex>& lock){
  task.sampleStack();
  const auto now=Clock::now();
  task.readyAt=until;
  waiting.push_back(&task);
  if(task.resource)inherit();
  yielding=until<=now ? &task : nullptr;
  finishDispatch(now);
  changed.notify_all();
  awaitTurn(task,lock);
 }
 void checkpoint(){
  std::unique_lock<std::mutex> lock(mutex);
  current->sampleStack();
  const auto now=Clock::now();
  expire(now);
  // A busy setup()/loop() can starve other tasks without returning to the
  // command loop. Report from its checkpoints on the protocol thread only.
  if(!current->id && lastTaskId && heartbeat && now-lastReport>=std::chrono::milliseconds(100)){
   lastReport=now;
   heartbeat();
  }
  Task* higher=nullptr;
  for(auto* t:waiting)
   if(!t->suspended && t->readyAt<=now && t->priority>current->priority
      && (!higher || t->priority>higher->priority))higher=t;
  if(!higher){
   if(now-sliceStart<std::chrono::milliseconds(1))return;
   const bool peer=std::any_of(waiting.begin(),waiting.end(),[&](Task* t){
    return !t->suspended && t->readyAt<=now && t->priority==current->priority;
   });
   if(!peer)return;
  }else if(!trace.empty() && trace.back().endUs<0)trace.back().interruptedBy=higher->name;
  park(*current,now,lock);
 }
 void end(Task& task){
  task.ended=true;
  task.resource=nullptr;
  waiting.erase(std::remove(waiting.begin(),waiting.end(),&task),waiting.end());
  if(running==&task)finishDispatch(Clock::now());
  if(yielding==&task)yielding=nullptr;
  // Deleting an owner does not unlock a FreeRTOS mutex.
  for(auto& r:resources)if(r->owner==&task)r->owner=nullptr;
  inherit();
  changed.notify_all();
 }
};
inline Scheduler scheduler;
inline void checkpoint(){if(current)scheduler.checkpoint();}
inline void pause(Clock::duration duration){
 if(!current){std::this_thread::sleep_for(duration);return;}
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 scheduler.park(*current,Clock::now()+duration,lock);
}
}
using TaskHandle_t=twinTasks::Task*;
using QueueHandle_t=twinTasks::Resource*;
using SemaphoreHandle_t=QueueHandle_t;
inline TaskHandle_t xTaskGetCurrentTaskHandle(){return twinTasks::current;}
inline UBaseType_t uxTaskPriorityGet(TaskHandle_t task){
 std::lock_guard<std::mutex> lock(twinTasks::scheduler.mutex);
 return (task ? task : twinTasks::current)->priority;
}
inline void vTaskPrioritySet(TaskHandle_t task,unsigned priority){
 using namespace twinTasks;
 {
  std::lock_guard<std::mutex> lock(scheduler.mutex);
  (task ? task : current)->base=priority;
  scheduler.inherit();
 }
 checkpoint();
}
inline void vTaskSuspend(TaskHandle_t task){
 using namespace twinTasks;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 if(!task)task=current;
 if(task->ended)return;
 task->suspended=true;
 task->resource=nullptr;
 scheduler.inherit();
 if(task==current)scheduler.park(*task,Clock::time_point::max(),lock);
}
inline void vTaskResume(TaskHandle_t task){
 using namespace twinTasks;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 if(!task || !task->suspended || task->ended)return;
 task->suspended=false;
 task->readyAt=Clock::now();
 scheduler.changed.notify_all();
 lock.unlock();
 checkpoint();
}
inline void vTaskDelete(TaskHandle_t task){
 using namespace twinTasks;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 if(!task)task=current;
 if(task->ended)return;
 if(task==current && task->id)throw Deleted{};
 scheduler.end(*task);
 if(task==current)scheduler.awaitTurn(*task,lock);
}
inline BaseType_t xTaskCreate(TaskFunction_t function,const char* name,uint32_t stack,void* parameter,unsigned priority,TaskHandle_t* handle){
 if(!function)return pdFAIL;
 using namespace twinTasks;
 try {
  auto task=std::make_shared<Task>(Task{priority,name && *name ? std::string(name).substr(0,32) : "Task"});
  std::unique_lock<std::mutex> lock(scheduler.mutex);
  auto& tasks=scheduler.tasks;
  if(stack>scheduler.freeHeap())return pdFAIL;
  task->stackBytes=stack;
  if(tasks.size()>=64)tasks.erase(std::remove_if(tasks.begin(),tasks.end(),[](auto& t){return t->ended && t->id;}),tasks.end());
  task->id=scheduler.lastTaskId+1;
  task->readyAt=Clock::now();
  tasks.push_back(task);
  scheduler.waiting.push_back(task.get());
  try {
   std::thread([task,function,parameter]{
    current=task.get();
    try {
     std::unique_lock<std::mutex> lock(scheduler.mutex);
     scheduler.awaitTurn(*task,lock);
     lock.unlock();
     function(parameter);
    } catch(const Deleted&) {}
    std::lock_guard<std::mutex> lock(scheduler.mutex);
    if(!task->ended)scheduler.end(*task);
   }).detach();
  } catch(...){
   scheduler.waiting.pop_back();
   tasks.pop_back();
   throw;
  }
  scheduler.lastTaskId=task->id;
  if(handle)*handle=task.get();
  scheduler.changed.notify_all();
 } catch(...){return pdFAIL;}
 checkpoint();
 return pdPASS;
}
namespace twinTasks {
inline Resource* create(Resource::Kind kind,unsigned capacity,unsigned width,unsigned initial){
 if(!capacity || initial>capacity)return nullptr;
 std::lock_guard<std::mutex> lock(scheduler.mutex);
 if(width && capacity>scheduler.freeHeap()/width)return nullptr;
 auto resource=std::make_shared<Resource>(Resource{kind,++scheduler.lastResourceId,capacity,width,initial});
 scheduler.resources.push_back(resource);
 return resource.get();
}
// Send/give and receive/take share the same bounded-buffer wait semantics.
// A woken task must retry, keeping its original absolute timeout.
inline int transfer(Resource* r,bool send,const void* source,void* dest,TickType_t ticks){
 if(!r || !current || (r->width && !(send ? source : dest)))return pdFALSE;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 auto& resources=scheduler.resources;
 auto found=std::find_if(resources.begin(),resources.end(),[r](auto& p){return p.get()==r;});
 if(found==resources.end())return pdFALSE;
 auto keepAlive=*found;
 const auto until=ticks==portMAX_DELAY ? Clock::time_point::max() : Clock::now()+std::chrono::milliseconds(ticks);
 if(send && r->kind==Resource::Mutex && r->owner!=current)return pdFALSE;
 while(send ? r->count==r->capacity : !r->count){
  if(r->deleted || !ticks || Clock::now()>=until)return pdFALSE;
  current->resource=r;
  current->sending=send;
  scheduler.park(*current,until,lock);
 }
 if(r->deleted)return pdFALSE;
 if(r->width){
  if(send){
   r->messages.emplace_back(r->width);
   std::memcpy(r->messages.back().data(),source,r->width);
  }else{
   std::memcpy(dest,r->messages.front().data(),r->width);
   r->messages.pop_front();
  }
 }
 if(send)++r->count;else --r->count;
 scheduler.expire(Clock::now());
 if(r->kind==Resource::Mutex){
  r->owner=send ? nullptr : current;
  scheduler.inherit();
 }
 scheduler.wake(*r,!send);
 lock.unlock();
 checkpoint();
 return pdTRUE;
}
}
inline SemaphoreHandle_t xSemaphoreCreateMutex(){return twinTasks::create(twinTasks::Resource::Mutex,1,0,1);}
inline SemaphoreHandle_t xSemaphoreCreateBinary(){return twinTasks::create(twinTasks::Resource::Binary,1,0,0);}
inline SemaphoreHandle_t xSemaphoreCreateCounting(unsigned n,unsigned initial){return twinTasks::create(twinTasks::Resource::Counting,n,0,initial);}
inline int xSemaphoreTake(SemaphoreHandle_t r,TickType_t ticks){return twinTasks::transfer(r,false,nullptr,nullptr,ticks);}
inline int xSemaphoreGive(SemaphoreHandle_t r){return twinTasks::transfer(r,true,nullptr,nullptr,0);}
inline QueueHandle_t xQueueCreate(unsigned n,unsigned width){return twinTasks::create(twinTasks::Resource::Queue,n,width,0);}
inline int xQueueSend(QueueHandle_t r,const void* data,TickType_t ticks){return twinTasks::transfer(r,true,data,nullptr,ticks);}
inline int xQueueSendToBack(QueueHandle_t r,const void* data,TickType_t ticks){return xQueueSend(r,data,ticks);}
inline int xQueueReceive(QueueHandle_t r,void* data,TickType_t ticks){return twinTasks::transfer(r,false,nullptr,data,ticks);}
inline unsigned uxQueueMessagesWaiting(QueueHandle_t r){return r ? r->count : 0;}
inline unsigned uxSemaphoreGetCount(SemaphoreHandle_t r){return uxQueueMessagesWaiting(r);}
inline void vQueueDelete(QueueHandle_t r){
 using namespace twinTasks;
 if(!r)return;
 std::unique_lock<std::mutex> lock(scheduler.mutex);
 r->deleted=true;
 r->owner=nullptr;
 for(auto* task:scheduler.waiting)if(task->resource==r){
  task->resource=nullptr;
  task->readyAt=Clock::now();
 }
 auto& list=scheduler.resources;
 list.erase(std::remove_if(list.begin(),list.end(),[r](auto& p){return p.get()==r;}),list.end());
 scheduler.inherit();
 scheduler.changed.notify_all();
 lock.unlock();
 checkpoint();
}
inline void vSemaphoreDelete(SemaphoreHandle_t r){vQueueDelete(r);}
'''
