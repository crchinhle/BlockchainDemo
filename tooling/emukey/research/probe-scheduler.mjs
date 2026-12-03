/** Fixed monotonic schedule, bounded concurrency, explicit missed slots. */
export async function probeScheduler({cohort,intervalMs=100,concurrency=1,stopped,request,record,now=()=>performance.now(),wall=()=>Date.now(),sleep=ms=>new Promise(r=>setTimeout(r,ms))}){
 const origin=now(),originUtc=wall(),tasks=new Set();let sequence=0;
 while(!stopped()){
  const due=origin+sequence*intervalMs;await sleep(Math.max(0,due-now()));if(stopped())break;
  const slot={cohort,sequence:sequence++,scheduledMonoMs:due,scheduledAt:originUtc+due-origin,dispatchMonoMs:now(),inFlight:tasks.size};slot.dispatchLagMs=slot.dispatchMonoMs-due;
  if(tasks.size>=concurrency){await record({type:'probe-slot',...slot,outcome:'DROPPED',reason:'OBSERVER_CONCURRENCY'});continue;}
  const task=(async()=>{const at=wall(),mono=now();await record({type:'probe-slot',...slot,outcome:'SENT',startedAt:at});try{
   const r=await request();await record({type:'probe',...slot,startedAt:at,endedAt:wall(),startedMonoMs:mono,endedMonoMs:now(),latencyMs:now()-mono,...r});
  }catch(e){await record({type:'probe',...slot,startedAt:at,endedAt:wall(),startedMonoMs:mono,endedMonoMs:now(),latencyMs:now()-mono,decision:/Timeout|Abort/.test(e.name)?'TIMEOUT':'ERROR',reason:e.name});}})();
  tasks.add(task);void task.finally(()=>tasks.delete(task));
 }
 await Promise.all(tasks);
}
