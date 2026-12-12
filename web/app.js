const $=id=>document.getElementById(id);
const clock=h=>(h%12||12)+(h<12?" AM":" PM");
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const average=(rows,key)=>(rows.reduce((sum,h)=>sum+h[key],0)/rows.length).toFixed(1);
let currentUrl,version=0;
async function json(url,options) {
  const r=await fetch(url,options);
  if(!r.ok) throw Error("Request failed (HTTP "+r.status+"). Check the API and try again.");
  return r.json();
}
function display(state,title,note) {
  $("state").className=state;
  $("state").textContent=state[0].toUpperCase()+state.slice(1);
  $("window").textContent=title;
  $("note").textContent=note;
  $("weather").hidden=true;
  $("check").hidden=true;
}
function present(data) {
  if(data.status==="failed") return display("failed","Forecast unavailable",data.error);
  const start=data.start;
  if(start===null) {
    display("completed","No suitable window","Every three-hour block missed at least one rule. Consider drying indoors.");
  } else {
    const chosen=data.hours.filter(h=>h.hour>=start&&h.hour<start+3);
    display("completed",clock(start)+" – "+clock(start+3),
     (data.preference==="earliest"?"Earliest qualifying block. ":"Driest qualifying block. ")+
     "Peak rain chance "+Math.max(...chosen.map(h=>h.rain))+"%, average humidity "+
     average(chosen,"humidity")+"%, average wind "+average(chosen,"wind")+" km/h.");
  }
  $("strip").replaceChildren();
  for(const h of data.hours) {
    const cell=document.createElement("div"), chance=document.createElement("b");
    cell.className="slot"+(start!==null&&h.hour>=start&&h.hour<start+3?" selected":"");
    chance.textContent=h.rain+"%";
    cell.append(clock(h.hour),chance);
    cell.title="Humidity "+h.humidity+"% / wind "+h.wind+" km/h";
    $("strip").append(cell);
  }
  $("weather").hidden=false;
}
async function poll(token) {
  $("check").hidden=true;
  try {
    for(let i=0;i<120;i++) {
      await wait(1000);
      if(token!==version) return;
      const result=await json(currentUrl);
      if(token!==version) return;
      if(result.status!=="queued") return present(result);
      if(i===9) $("note").textContent="Your request is saved. Waiting for the worker to return its forecast.";
    }
    $("note").textContent="Still queued. Check that RabbitMQ and the worker are running, then check again.";
    $("check").hidden=false;
  } catch(e) {
    if(token===version) {display("offline","Waiting for the API",e.message);$("check").hidden=false;}
  }
}
$("check").onclick=()=>poll(++version);
$("plan").onsubmit=async event=>{
  event.preventDefault();
  const token=++version;
  $("find").disabled=true;
  $("ref").hidden=true;
  const form={city:$("city").value,preference:$("preference").value};
  $("location").textContent=form.city.toUpperCase();
  try {
    const job=await json("/api/plans",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(form)});
    currentUrl=job.url;
    $("job").href=currentUrl;
    $("ref").hidden=false;
    $("location").textContent=job.city.toUpperCase()+" / "+job.day+" / LOCAL TIME";
    display("queued","Checking tomorrow’s forecast…","Request "+job.id.slice(0,8)+" is in the queue.");
    poll(token);
  } catch(e) {display("failed","Couldn’t submit the plan",e.message);}
  finally {$("find").disabled=false;}
};
json("/api/cities").then(cities=>{
  Object.keys(cities).forEach(city=>$("city").add(new Option(city,city)));
  $("find").disabled=false;
}).catch(e=>display("offline","Reload when the API is available",e.message));
