const $ = (id) => document.getElementById(id);
let atmosData = null;
let hekateData = null;
let homebrewData = null;
const uploads = {atmosphere:null, hekate:null, sigpatches:null, homebrew:null};
let activeJob = null;
let jobPurpose = "update";

function escapeHtml(value){
  return String(value).replace(/[&<>'"]/g,char=>({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"})[char]);
}
function fmtBytes(n){
  if(!n) return "0 B";
  const units=["B","KB","MB","GB","TB"]; let i=0,x=n;
  while(x>=1024&&i<units.length-1){x/=1024;i++}
  return `${x.toFixed(i>1?1:0)} ${units[i]}`;
}
async function api(url,opts={}){
  const response=await fetch(url,opts);
  const data=await response.json();
  if(!response.ok||data.error) throw new Error(data.error||`HTTP ${response.status}`);
  return data;
}
function jsonOptions(body,method="POST"){
  return {method,headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
}
function setState(text,cls="idle"){$("jobState").textContent=text;$("jobState").className=`jobState ${cls}`}
function updateProgress(percent){$("progressBar").style.width=`${percent}%`;$("progressText").textContent=`${percent}%`}

function currentVolume(){
  const option=$("sdSelect").selectedOptions[0];
  if(!option)return null;
  try{return JSON.parse(option.dataset.info)}catch{return null}
}
function updateSdInfo(){
  const volume=currentVolume();
  if(!volume){$("sdInfo").textContent="No SD card selected.";return}
  const flags=[];
  if(volume.has_atmosphere)flags.push("Atmosphère");
  if(volume.has_bootloader)flags.push("Hekate/bootloader");
  if(volume.has_nintendo)flags.push("Nintendo folder");
  $("sdInfo").innerHTML=`<b>${escapeHtml(volume.name)}</b><br>${fmtBytes(volume.free)} free of ${fmtBytes(volume.total)}${flags.length?`<br>Detected: ${flags.join(", ")}`:""}`;
  if(volume.has_fusee_hekate)$("fuseeTarget").value="hekate";
  else if(volume.has_fusee_root)$("fuseeTarget").value="root";
  else $("fuseeTarget").value="none";
  $("replacePayload").checked=!!volume.has_payload_bin;
}
async function loadVolumes(){
  try{
    const data=await api("/api/volumes");
    const select=$("sdSelect");select.innerHTML="";
    const candidates=data.volumes.filter(volume=>volume.writable);
    if(!candidates.length){
      select.innerHTML='<option value="">No writable volumes found</option>';
    }else{
      for(const volume of candidates){
        const option=document.createElement("option");
        option.value=volume.path;option.textContent=`${volume.name} — ${fmtBytes(volume.free)} free`;option.dataset.info=JSON.stringify(volume);select.appendChild(option);
      }
      const likely=[...select.options].find(option=>{const volume=JSON.parse(option.dataset.info);return volume.has_atmosphere||volume.has_nintendo||volume.has_bootloader});
      if(likely)select.value=likely.value;
    }
    updateSdInfo();
  }catch(error){alert(`Could not list mounted volumes: ${error.message}`)}
}

function fillReleaseSelect(data,releaseId,assetId,kind,extensions=[".zip"]){
  const releases=$(releaseId);releases.innerHTML="";
  if(!data.releases.length){releases.innerHTML='<option value="">No releases found</option>';$(assetId).innerHTML='<option value="">No supported assets found</option>';return}
  data.releases.forEach((release,index)=>{
    const option=document.createElement("option");option.value=index;option.textContent=`${release.tag} — ${release.name} — ${release.date}${release.prerelease?" (pre-release)":""}`;releases.appendChild(option);
  });
  const refreshAssets=()=>{
    const release=data.releases[Number(releases.value||0)];
    const assets=$(assetId);assets.innerHTML="";
    const matches=release.assets.filter(asset=>extensions.some(ext=>asset.name.toLowerCase().endsWith(ext)));
    if(!matches.length){assets.innerHTML='<option value="">No supported assets in this release</option>';return}
    matches.forEach(asset=>{const option=document.createElement("option");option.value=asset.url;option.textContent=`${asset.name} (${fmtBytes(asset.size)})`;option.dataset.name=asset.name;assets.appendChild(option)});
    const preferred=[...assets.options].find(option=>new RegExp(kind,"i").test(option.dataset.name));
    if(preferred)assets.value=preferred.value;
  };
  releases.onchange=refreshAssets;refreshAssets();
}
async function loadReleases(kind){
  const config={
    atmosphere:{repo:"atmosRepo",button:"loadAtmos",release:"atmosRelease",asset:"atmosAsset",extensions:[".zip"]},
    hekate:{repo:"hekateRepo",button:"loadHekate",release:"hekateRelease",asset:"hekateAsset",extensions:[".zip"]},
    homebrew:{repo:"homebrewRepo",button:"loadHomebrew",release:"homebrewRelease",asset:"homebrewAsset",extensions:[".zip",".nro"]}
  }[kind];
  const button=$(config.button);button.disabled=true;button.textContent="Loading…";
  try{
    const data=await api(`/api/releases?repo=${encodeURIComponent($(config.repo).value)}`);
    if(kind==="atmosphere")atmosData=data;else if(kind==="hekate")hekateData=data;else homebrewData=data;
    fillReleaseSelect(data,config.release,config.asset,kind,config.extensions);
  }catch(error){alert(error.message)}finally{button.disabled=false;button.textContent="Load releases"}
}

function uploadElements(kind){
  const map={
    atmosphere:["atmosZipInput","atmosUploadStatus","useAtmos"],
    hekate:["hekateZipInput","hekateUploadStatus","useHekate"],
    sigpatches:["sigpatchesZipInput","sigpatchesUploadStatus","useSigpatches"],
    homebrew:["homebrewFileInput","homebrewUploadStatus","useHomebrew"]
  };
  const [input,status,enabled]=map[kind];return{input:$(input),status:$(status),enabled:$(enabled)};
}
async function uploadFile(kind,file){
  if(!file)return;
  const elements=uploadElements(kind);
  const allowed=kind==="homebrew"?/\.(zip|nro)$/i:/\.zip$/i;
  if(!allowed.test(file.name)){alert(kind==="homebrew"?"Choose a ZIP or NRO file.":"Choose a ZIP file.");return}
  elements.status.textContent=`Uploading ${file.name}…`;elements.enabled.checked=true;
  try{
    const data=await api(`/api/upload?name=${encodeURIComponent(file.name)}`,{method:"POST",headers:{"Content-Type":"application/octet-stream"},body:await file.arrayBuffer()});
    uploads[kind]=data;elements.status.textContent=`${data.filename} • ${fmtBytes(data.size)} • SHA-256 ${data.sha256.slice(0,12)}…`;
  }catch(error){uploads[kind]=null;elements.status.textContent=`Error: ${error.message}`;alert(error.message)}
}
function initDropZones(){
  document.querySelectorAll(".dropZone[data-upload-kind]").forEach(zone=>{
    const kind=zone.dataset.uploadKind;const{input}=uploadElements(kind);
    zone.querySelector(`[data-browse="${kind}"]`).onclick=()=>input.click();input.onchange=event=>uploadFile(kind,event.target.files[0]);
    ["dragenter","dragover"].forEach(name=>zone.addEventListener(name,event=>{event.preventDefault();zone.classList.add("drag")}));
    ["dragleave","drop"].forEach(name=>zone.addEventListener(name,event=>{event.preventDefault();zone.classList.remove("drag")}));
    zone.addEventListener("drop",event=>uploadFile(kind,event.dataTransfer.files[0]));
  });
}

function sourceFor(kind){return document.querySelector(`input[name="${kind}Source"]:checked`).value}
function updateSourcePanels(kind){
  const source=sourceFor(kind);const prefix=kind;
  ["Github","Direct","Local"].forEach(panel=>{const element=$(`${prefix}${panel}Panel`);if(element)element.hidden=source!==panel.toLowerCase()});
}
function selectedRelease(data,selectId){return data?.releases[Number($(selectId).value||0)]||null}
function selectedAsset(selectId){const option=$(selectId).selectedOptions[0];return option&&option.value?{url:option.value,name:option.dataset.name||option.textContent}:null}
function findFusee(release){return release?.assets.find(asset=>asset.name.toLowerCase()==="fusee.bin")||null}
function localPackage(kind,label){
  const upload=uploads[kind];if(!upload)throw new Error(`Choose a local ${label} file first.`);
  return{kind,label:`${label} — ${upload.filename}`,upload_id:upload.upload_id,filename:upload.filename,file_type:upload.filename.toLowerCase().endsWith(".nro")?"nro":"zip"};
}
function homebrewPackage(){
  const source=sourceFor("homebrew");let filename,url,uploadId;
  if(source==="github"){
    if(!homebrewData)throw new Error("Load the Homebrew releases first.");
    const asset=selectedAsset("homebrewAsset");if(!asset)throw new Error("Select a Homebrew ZIP or NRO asset.");filename=asset.name;url=asset.url;
  }else if(source==="direct"){
    url=$("homebrewDirectUrl").value.trim();if(!url.startsWith("https://"))throw new Error("Enter a direct HTTPS URL.");
    try{filename=decodeURIComponent(new URL(url).pathname.split("/").pop())}catch{throw new Error("Enter a valid direct URL.")}
    if(!/\.(zip|nro)$/i.test(filename))throw new Error("The direct URL must point to a .zip or .nro file.");
  }else{
    const pkg=localPackage("homebrew","Homebrew");filename=pkg.filename;uploadId=pkg.upload_id;
  }
  const fileType=filename.toLowerCase().endsWith(".nro")?"nro":"zip";
  return{kind:"homebrew",label:`Homebrew — ${filename}`,filename,file_type:fileType,download_url:url||"",upload_id:uploadId||"",app_name:$("homebrewAppName").value.trim()};
}

function collectPackages(){
  const packages=[];
  if($("useAtmos").checked){
    if(sourceFor("atmos")==="local")packages.push(localPackage("atmosphere","Atmosphère"));
    else{
      if(!atmosData)throw new Error("Load the Atmosphère releases first.");const release=selectedRelease(atmosData,"atmosRelease");const asset=selectedAsset("atmosAsset");if(!release||!asset)throw new Error("No Atmosphère ZIP asset is selected.");const fusee=findFusee(release);
      packages.push({kind:"atmosphere",label:`Atmosphère ${release.tag}`,filename:asset.name,file_type:"zip",zip_url:asset.url,fusee_target:$("fuseeTarget").value,fusee_url:fusee?.url||""});
    }
  }
  if($("useHekate").checked){
    let pkg;
    if(sourceFor("hekate")==="local")pkg=localPackage("hekate","Hekate");
    else{if(!hekateData)throw new Error("Load the Hekate releases first.");const release=selectedRelease(hekateData,"hekateRelease");const asset=selectedAsset("hekateAsset");if(!release||!asset)throw new Error("No Hekate ZIP asset is selected.");pkg={kind:"hekate",label:`Hekate ${release.tag}`,filename:asset.name,file_type:"zip",zip_url:asset.url}}
    pkg.replace_payload_bin=$("replacePayload").checked;packages.push(pkg);
  }
  if($("useSigpatches").checked)packages.push(localPackage("sigpatches","Sigpatches"));
  if($("useHomebrew").checked)packages.push(homebrewPackage());
  return packages;
}
async function askBackupChoice(packages,sd){
  $("installSummary").innerHTML=`<b>${packages.length} package${packages.length===1?"":"s"}</b><span>${escapeHtml(sd)}</span>`;
  const dialog=$("backupDialog");dialog.showModal();
  return new Promise(resolve=>dialog.addEventListener("close",()=>resolve(dialog.returnValue),{once:true}));
}
async function startInstall(){
  const sd=$("sdSelect").value;if(!sd){alert("Select an SD card first.");return}
  let packages;try{packages=collectPackages()}catch(error){alert(error.message);return}
  if(!packages.length){alert("Select at least one package.");return}
  const choice=await askBackupChoice(packages,sd);if(choice==="cancel"||!choice)return;
  await submitJob("/api/install",{sd_root:sd,packages,create_backup:choice==="backup"},"update");
}
async function submitJob(url,body,purpose){
  $("installBtn").disabled=true;$("logBox").textContent="Starting…";updateProgress(0);setState("Starting","running");$("backupText").textContent="";
  try{const data=await api(url,jsonOptions(body));activeJob=data.job_id;jobPurpose=purpose;location.hash="updater";pollJob()}
  catch(error){setState("Error","error");$("logBox").textContent+=`\nERROR: ${error.message}`;$("installBtn").disabled=false}
}
async function pollJob(){
  if(!activeJob)return;
  try{
    const job=await api(`/api/jobs/${activeJob}`);updateProgress(job.percent||0);$("logBox").textContent=(job.logs||[]).join("\n")||"Waiting…";$("logBox").scrollTop=$("logBox").scrollHeight;$("backupText").textContent=job.backup?`Backup: ${job.backup}`:"";
    if(job.state==="done"){
      setState("Done","done");$("installBtn").disabled=false;activeJob=null;await loadBackups();
      alert(jobPurpose==="restore"?"Backup restored. A safety backup was created before the restore.":"Update complete. Eject the SD card in Finder before removing it.");return;
    }
    if(job.state==="error"){setState("Error","error");$("installBtn").disabled=false;activeJob=null;await loadBackups();alert(`The operation stopped:\n${job.error}`);return}
    setState(job.state==="queued"?"Queued":"Working…","running");setTimeout(pollJob,650);
  }catch(error){setState("Connection error","error");$("logBox").textContent+=`\nCould not read status: ${error.message}`;setTimeout(pollJob,1500)}
}

function backupCard(backup){
  const packages=(backup.packages||[]).join(", ")||"No package description";
  const created=backup.created?new Date(backup.created).toLocaleString():"Unknown date";
  return `<article class="backupItem" data-id="${escapeHtml(backup.id)}">
    <div class="backupMain"><div class="backupName">${escapeHtml(backup.name)}</div><div class="backupMeta">${escapeHtml(created)} • ${escapeHtml(backup.sd_name||"Unknown volume")} • ${backup.item_count} changes • ${fmtBytes(backup.size)}</div><div class="backupPackages">${escapeHtml(packages)}</div></div>
    <span class="backupStatus ${escapeHtml(backup.status)}">${escapeHtml(backup.status)}</span>
    <div class="backupActions"><button data-action="rename">Rename</button><button data-action="restore" class="restoreButton">Restore</button><button data-action="delete" class="deleteButton">Delete</button></div>
  </article>`;
}
async function loadBackups(){
  try{const data=await api("/api/backups");$("backupFolder").textContent=`Stored in: ${data.folder}`;$("backupList").innerHTML=data.backups.length?data.backups.map(backupCard).join(""):'<div class="emptyState">No backups yet. You can create one before your next update.</div>'}
  catch(error){$("backupList").innerHTML=`<div class="emptyState errorText">Could not load backups: ${escapeHtml(error.message)}</div>`}
}
async function backupAction(event){
  const button=event.target.closest("button[data-action]");if(!button)return;
  const card=button.closest(".backupItem");const id=card.dataset.id;const name=card.querySelector(".backupName").textContent;const action=button.dataset.action;
  try{
    if(action==="rename"){
      const next=prompt("Enter a new backup name:",name);if(next===null||next.trim()===name)return;await api(`/api/backups/${encodeURIComponent(id)}/rename`,jsonOptions({name:next.trim()}));await loadBackups();
    }else if(action==="delete"){
      if(!confirm(`Permanently delete the backup “${name}”?\n\nThis cannot be undone.`))return;await api(`/api/backups/${encodeURIComponent(id)}`,{method:"DELETE"});await loadBackups();
    }else{
      const sd=$("sdSelect").value;if(!sd){alert("Select the SD card you want to restore to first.");return}
      if(!confirm(`Restore “${name}” to:\n${sd}\n\nFiles replaced by the update will be restored, and files introduced by that update will be removed. A safety backup of the current state will be created first.`))return;
      await submitJob(`/api/backups/${encodeURIComponent(id)}/restore`,{sd_root:sd},"restore");
    }
  }catch(error){alert(error.message)}
}
async function openBackups(){try{await api("/api/backups/open",{method:"POST"})}catch(error){alert(error.message)}}
async function quitApp(){
  if(activeJob){alert("Wait for the current operation to finish before quitting.");return}if(!confirm("Quit Switch SD Updater?"))return;
  try{await api("/api/shutdown",{method:"POST"});setState("Stopped","idle");$("healthDot").style.background="var(--muted)";$("healthText").textContent="server stopped";$("quitBtn").disabled=true;$("installBtn").disabled=true}catch(error){alert(`Could not quit the app: ${error.message}`)}
}

async function init(){
  try{const health=await api("/api/health");$("healthDot").style.background="var(--accent)";$("healthText").textContent=`${health.standalone?"standalone app":"local server"} ${health.version}`}catch{$("healthDot").style.background="var(--danger)";$("healthText").textContent="server unavailable"}
  $("refreshVolumes").onclick=loadVolumes;$("sdSelect").onchange=updateSdInfo;$("loadAtmos").onclick=()=>loadReleases("atmosphere");$("loadHekate").onclick=()=>loadReleases("hekate");$("loadHomebrew").onclick=()=>loadReleases("homebrew");$("installBtn").onclick=startInstall;$("quitBtn").onclick=quitApp;
  $("refreshBackups").onclick=loadBackups;$("openBackups").onclick=openBackups;$("backupList").onclick=backupAction;
  ["atmos","hekate","homebrew"].forEach(kind=>document.querySelectorAll(`input[name="${kind}Source"]`).forEach(input=>input.onchange=()=>updateSourcePanels(kind)));
  initDropZones();["atmos","hekate","homebrew"].forEach(updateSourcePanels);
  await Promise.all([loadVolumes(),loadBackups(),loadReleases("atmosphere"),loadReleases("hekate")]);
}
init();
