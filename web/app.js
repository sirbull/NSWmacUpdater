const $ = (id) => document.getElementById(id);
let atmosData = null;
let hekateData = null;
let uploadInfo = null;
let activeJob = null;
let pollTimer = null;

function fmtBytes(n){
  if(!n) return "0 B";
  const units=["B","KB","MB","GB","TB"]; let i=0,x=n;
  while(x>=1024&&i<units.length-1){x/=1024;i++}
  return `${x.toFixed(i>1?1:0)} ${units[i]}`;
}
async function api(url, opts={}){
  const r = await fetch(url, opts);
  const data = await r.json();
  if(!r.ok || data.error) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}
function setState(text, cls="idle"){
  $("jobState").textContent=text;
  $("jobState").className=`jobState ${cls}`;
}
function updateProgress(p){
  $("progressBar").style.width=`${p}%`;
  $("progressText").textContent=`${p} %`;
}
function currentVolume(){
  const opt=$("sdSelect").selectedOptions[0];
  if(!opt) return null;
  try{return JSON.parse(opt.dataset.info)}catch{return null}
}
function updateSdInfo(){
  const v=currentVolume();
  if(!v){$("sdInfo").textContent="Ingen SD valgt."; return}
  const flags=[];
  if(v.has_atmosphere) flags.push("Atmosphère");
  if(v.has_bootloader) flags.push("Hekate/bootloader");
  if(v.has_nintendo) flags.push("Nintendo-mappe");
  $("sdInfo").innerHTML=`<b>${v.name}</b><br>${fmtBytes(v.free)} ledig av ${fmtBytes(v.total)}${flags.length?`<br>Fant: ${flags.join(", ")}`:""}`;
  if(v.has_fusee_hekate) $("fuseeTarget").value="hekate";
  else if(v.has_fusee_root) $("fuseeTarget").value="root";
  else $("fuseeTarget").value="none";
  $("replacePayload").checked=!!v.has_payload_bin;
}
async function loadVolumes(){
  const d=await api("/api/volumes");
  const sel=$("sdSelect"); sel.innerHTML="";
  const candidates=d.volumes.filter(v=>v.writable);
  if(!candidates.length){
    sel.innerHTML='<option value="">Ingen skrivbare volumer funnet</option>';
  } else {
    for(const v of candidates){
      const o=document.createElement("option");
      o.value=v.path;
      o.textContent=`${v.name} — ${fmtBytes(v.free)} ledig`;
      o.dataset.info=JSON.stringify(v);
      sel.appendChild(o);
    }
    const likely=[...sel.options].find(o=>{
      const v=JSON.parse(o.dataset.info);
      return v.has_atmosphere || v.has_nintendo || v.has_bootloader;
    });
    if(likely) sel.value=likely.value;
  }
  updateSdInfo();
}
function fillReleaseSelect(data, releaseId, assetId, kind){
  const rs=$(releaseId); rs.innerHTML="";
  data.releases.forEach((r,i)=>{
    const o=document.createElement("option");
    o.value=i;
    o.textContent=`${r.tag} — ${r.name} — ${r.date}${r.prerelease?" (pre-release)":""}`;
    rs.appendChild(o);
  });
  const refreshAssets=()=>{
    const idx=Number(rs.value||0);
    const rel=data.releases[idx];
    const as=$(assetId); as.innerHTML="";
    const zips=rel.assets.filter(a=>a.name.toLowerCase().endsWith(".zip"));
    zips.forEach((a)=>{
      const o=document.createElement("option");
      o.value=a.url; o.textContent=`${a.name} (${fmtBytes(a.size)})`;
      o.dataset.name=a.name; as.appendChild(o);
    });
    if(kind==="atmosphere"){
      const preferred=[...as.options].find(o=>/atmosphere/i.test(o.dataset.name));
      if(preferred) as.value=preferred.value;
    }
    if(kind==="hekate"){
      const preferred=[...as.options].find(o=>/hekate/i.test(o.dataset.name));
      if(preferred) as.value=preferred.value;
    }
  };
  rs.onchange=refreshAssets;
  refreshAssets();
}
async function loadReleases(kind){
  const repoId=kind==="atmosphere"?"atmosRepo":"hekateRepo";
  const button=kind==="atmosphere"?$("loadAtmos"):$("loadHekate");
  button.disabled=true; button.textContent="Henter…";
  try{
    const d=await api(`/api/releases?repo=${encodeURIComponent($(repoId).value)}`);
    if(kind==="atmosphere"){
      atmosData=d; fillReleaseSelect(d,"atmosRelease","atmosAsset","atmosphere");
    }else{
      hekateData=d; fillReleaseSelect(d,"hekateRelease","hekateAsset","hekate");
    }
  }catch(e){alert(e.message)}
  finally{
    button.disabled=false; button.textContent="Hent releases";
  }
}
async function uploadFile(file){
  if(!file) return;
  if(!file.name.toLowerCase().endsWith(".zip")){alert("Velg en ZIP-fil.");return}
  $("uploadStatus").textContent=`Laster opp ${file.name} …`;
  $("useLocal").checked=true;
  try{
    const buf=await file.arrayBuffer();
    const d=await api(`/api/upload?name=${encodeURIComponent(file.name)}`,{
      method:"POST",headers:{"Content-Type":"application/zip"},body:buf
    });
    uploadInfo=d;
    $("uploadStatus").textContent=`${d.filename} • ${fmtBytes(d.size)} • SHA-256 ${d.sha256.slice(0,12)}…`;
  }catch(e){
    uploadInfo=null; $("uploadStatus").textContent=`Feil: ${e.message}`; alert(e.message);
  }
}
function selectedRelease(data, selectId){
  if(!data) return null;
  return data.releases[Number($(selectId).value||0)];
}
function selectedAsset(selectId){
  const s=$(selectId); const o=s.selectedOptions[0];
  return o?{url:o.value,name:o.dataset.name||o.textContent}:null;
}
function findFusee(rel){
  if(!rel) return null;
  return rel.assets.find(a=>a.name==="fusee.bin") || null;
}
async function startInstall(){
  const sd=$("sdSelect").value;
  if(!sd){alert("Velg SD-kort først.");return}
  const packages=[];
  if($("useAtmos").checked){
    if(!atmosData){alert("Hent Atmosphère-releases først.");return}
    const rel=selectedRelease(atmosData,"atmosRelease");
    const asset=selectedAsset("atmosAsset");
    if(!asset){alert("Fant ingen Atmosphère ZIP-asset.");return}
    const fusee=findFusee(rel);
    packages.push({
      kind:"atmosphere",
      label:`Atmosphère ${rel.tag}`,
      zip_url:asset.url,
      fusee_target:$("fuseeTarget").value,
      fusee_url:fusee?fusee.url:""
    });
  }
  if($("useHekate").checked){
    if(!hekateData){alert("Hent Hekate-releases først.");return}
    const rel=selectedRelease(hekateData,"hekateRelease");
    const asset=selectedAsset("hekateAsset");
    if(!asset){alert("Fant ingen Hekate ZIP-asset.");return}
    packages.push({
      kind:"hekate",
      label:`Hekate ${rel.tag}`,
      zip_url:asset.url,
      replace_payload_bin:$("replacePayload").checked
    });
  }
  if($("useLocal").checked){
    if(!uploadInfo){alert("Velg eller dra inn en egen ZIP først.");return}
    packages.push({
      kind:"local",
      label:`Lokal ZIP — ${uploadInfo.filename}`,
      upload_id:uploadInfo.upload_id,
      filename:uploadInfo.filename
    });
  }
  if(!packages.length){alert("Velg minst én pakke.");return}
  if(!confirm(`Installere ${packages.length} pakke(r) på:\n${sd}\n\nDet tas backup av filer som overskrives.`)) return;

  $("installBtn").disabled=true;
  $("logBox").textContent="Starter …";
  updateProgress(0); setState("Starter","running");
  $("backupText").textContent="";
  try{
    const d=await api("/api/install",{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({sd_root:sd,packages})
    });
    activeJob=d.job_id;
    pollJob();
  }catch(e){
    setState("Feil","error"); $("logBox").textContent+=`\nFEIL: ${e.message}`;
    $("installBtn").disabled=false;
  }
}
async function pollJob(){
  if(!activeJob)return;
  try{
    const j=await api(`/api/jobs/${activeJob}`);
    updateProgress(j.percent||0);
    $("logBox").textContent=(j.logs||[]).join("\n") || "Venter …";
    $("logBox").scrollTop=$("logBox").scrollHeight;
    $("backupText").textContent=j.backup?`Backup: ${j.backup}`:"";
    if(j.state==="done"){
      setState("Ferdig","done"); $("installBtn").disabled=false; activeJob=null;
      alert("Ferdig. Mat ut SD-kortet fra Finder før du tar det ut.");
      return;
    }
    if(j.state==="error"){
      setState("Feil","error"); $("installBtn").disabled=false; activeJob=null;
      alert(`Oppdateringen stoppet:\n${j.error}`);
      return;
    }
    setState(j.state==="queued"?"I kø":"Jobber …","running");
    pollTimer=setTimeout(pollJob,650);
  }catch(e){
    setState("Kommunikasjonsfeil","error");
    $("logBox").textContent+=`\nKunne ikke lese status: ${e.message}`;
    pollTimer=setTimeout(pollJob,1500);
  }
}
function initDrop(){
  const dz=$("dropZone");
  $("browseZip").onclick=()=> $("zipInput").click();
  $("zipInput").onchange=(e)=>uploadFile(e.target.files[0]);
  ["dragenter","dragover"].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.add("drag")}));
  ["dragleave","drop"].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.remove("drag")}));
  dz.addEventListener("drop",e=>uploadFile(e.dataTransfer.files[0]));
}
async function init(){
  try{
    const h=await api("/api/health");
    $("healthDot").style.background="var(--accent)";
    $("healthText").textContent=`lokalserver ${h.version}`;
  }catch{
    $("healthDot").style.background="var(--danger)";
    $("healthText").textContent="server ikke tilgjengelig";
  }
  $("refreshVolumes").onclick=loadVolumes;
  $("sdSelect").onchange=updateSdInfo;
  $("loadAtmos").onclick=()=>loadReleases("atmosphere");
  $("loadHekate").onclick=()=>loadReleases("hekate");
  $("installBtn").onclick=startInstall;
  initDrop();
  await loadVolumes();
  await Promise.all([loadReleases("atmosphere"),loadReleases("hekate")]);
}
init();
