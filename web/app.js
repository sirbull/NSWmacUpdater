const $ = (id) => document.getElementById(id);
let atmosData = null;
let hekateData = null;
let homebrewData = null;
const uploads = {atmosphere:null, hekate:null, sigpatches:null, firmware:null, homebrew:null};
let activeJob = null;
let jobPurpose = "update";
const pageNames = new Set(["updater", "cleaner", "homebrew", "rcm", "backups"]);
const pageDescriptions={
  updater:"Update your Nintendo Switch SD card without Finder metadata. Existing files that are not part of an update package are always preserved.",
  cleaner:"Scan the entire selected SD card and remove only macOS Finder metadata that can cause compatibility problems.",
  homebrew:"Install a Homebrew ZIP or NRO on your SD card without mixing it into a full system update.",
  rcm:"Launch Hekate, fusee, or another payload to a compatible Switch that is already in RCM mode.",
  backups:"Review, restore, rename, or remove the backups created while updating your SD card."
};
const pageTitles={updater:"Updater",cleaner:"Clean SD card",homebrew:"Homebrew apps",rcm:"RCM Injector",backups:"Backups"};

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

function showAppDialog({title="Notice",message="",icon="i",input=null,actions=[{value:"ok",label:"OK",className:"primary compactPrimary"}]}){
  const dialog=$("appDialog");const inputWrap=$("appDialogInputWrap");const inputElement=$("appDialogInput");const actionArea=$("appDialogActions");
  $("appDialogTitle").textContent=title;$("appDialogMessage").textContent=message;$("appDialogIcon").textContent=icon;
  inputWrap.hidden=!input;
  if(input){$("appDialogInputLabel").textContent=input.label||"Value";inputElement.value=input.value||"";inputElement.placeholder=input.placeholder||""}
  actionArea.innerHTML="";
  for(const action of actions){const button=document.createElement("button");button.value=action.value;button.textContent=action.label;button.className=action.className||"ghost";actionArea.appendChild(button)}
  return new Promise(resolve=>{
    dialog.returnValue="";
    dialog.addEventListener("close",()=>resolve({value:dialog.returnValue,text:inputElement.value}),{once:true});
    dialog.showModal();
    if(input)setTimeout(()=>{inputElement.focus();inputElement.select()},0);
  });
}
async function showMessage(message,title="Notice"){await showAppDialog({title,message,icon:"i"})}
async function askConfirmation({title,message,confirmLabel="Continue",danger=false}){
  const response=await showAppDialog({title,message,icon:danger?"!":"?",actions:[{value:"cancel",label:"Cancel",className:"ghost"},{value:"confirm",label:confirmLabel,className:danger?"dangerGhost":"primary compactPrimary"}]});
  return response.value==="confirm";
}
async function askForText({title,message,label,value,submitLabel}){
  const response=await showAppDialog({title,message,icon:"✎",input:{label,value},actions:[{value:"cancel",label:"Cancel",className:"ghost"},{value:"confirm",label:submitLabel,className:"primary compactPrimary"}]});
  return response.value==="confirm"?response.text:null;
}

function currentPage(){
  const page=location.hash.replace(/^#/,"");
  return pageNames.has(page)?page:"updater";
}
function showCurrentPage(){
  const page=currentPage();
  document.querySelectorAll("[data-page]").forEach(section=>section.hidden=section.dataset.page!==page);
  document.querySelectorAll("[data-page-utility]").forEach(section=>section.hidden=!section.dataset.pages.split(",").includes(page));
  document.querySelectorAll("[data-page-only]").forEach(section=>section.hidden=section.dataset.pageOnly!==page);
  $("pageDescription").textContent=pageDescriptions[page];
  document.title=`${pageTitles[page]} · Switch SD Updater`;
  document.querySelectorAll("[data-page-link]").forEach(link=>{
    const active=link.dataset.pageLink===page;
    link.classList.toggle("active",active);
    if(active)link.setAttribute("aria-current","page");else link.removeAttribute("aria-current");
  });
}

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
  }catch(error){await showMessage(`Could not list mounted volumes: ${error.message}`,"Could not refresh volumes")}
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
    if(kind==="atmosphere"||kind==="hekate")populateRcmPayloadChoices();
  }catch(error){await showMessage(error.message,"Could not load releases")}finally{button.disabled=false;button.textContent="Load releases"}
}

function uploadElements(kind){
  const map={
    atmosphere:["atmosZipInput","atmosUploadStatus","useAtmos"],
    hekate:["hekateZipInput","hekateUploadStatus","useHekate"],
    sigpatches:["sigpatchesZipInput","sigpatchesUploadStatus","useSigpatches"],
    firmware:["firmwareZipInput","firmwareUploadStatus","useFirmware"],
    homebrew:["homebrewFileInput","homebrewUploadStatus"]
  };
  const [input,status,enabled]=map[kind];return{input:$(input),status:$(status),enabled:$(enabled)};
}
async function uploadFile(kind,file){
  if(!file)return;
  const elements=uploadElements(kind);
  const allowed=kind==="homebrew"?/\.(zip|nro)$/i:/\.zip$/i;
  if(!allowed.test(file.name)){await showMessage(kind==="homebrew"?"Choose a ZIP or NRO file.":"Choose a ZIP file.","Unsupported file");return}
  elements.status.textContent=`Uploading ${file.name}…`;if(elements.enabled)elements.enabled.checked=true;
  try{
    const data=await api(`/api/upload?name=${encodeURIComponent(file.name)}`,{method:"POST",headers:{"Content-Type":"application/octet-stream"},body:await file.arrayBuffer()});
    uploads[kind]=data;elements.status.textContent=`${data.filename} • ${fmtBytes(data.size)} • SHA-256 ${data.sha256.slice(0,12)}…`;
  }catch(error){uploads[kind]=null;elements.status.textContent=`Error: ${error.message}`;await showMessage(error.message,"Upload failed")}
  if(kind==="homebrew")updateHomebrewNroOptions();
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
  if(kind==="homebrew")updateHomebrewNroOptions();
}
function selectedRelease(data,selectId){return data?.releases[Number($(selectId).value||0)]||null}
function selectedAsset(selectId){const option=$(selectId).selectedOptions[0];return option&&option.value?{url:option.value,name:option.dataset.name||option.textContent}:null}
function findFusee(release){return release?.assets.find(asset=>asset.name.toLowerCase()==="fusee.bin")||null}
function homebrewFilename(){
  const source=sourceFor("homebrew");
  if(source==="github")return selectedAsset("homebrewAsset")?.name||"";
  if(source==="direct"){
    try{return decodeURIComponent(new URL($("homebrewDirectUrl").value.trim()).pathname.split("/").pop()||"")}catch{return ""}
  }
  return uploads.homebrew?.filename||"";
}
function updateHomebrewNroOptions(){
  $("homebrewNroOptions").hidden=!/\.nro$/i.test(homebrewFilename());
}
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
  return{kind:"homebrew",label:`Homebrew — ${filename}`,filename,file_type:fileType,download_url:url||"",upload_id:uploadId||"",app_name:fileType==="nro"?$("homebrewAppName").value.trim():""};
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
  if($("useFirmware").checked)packages.push(localPackage("firmware","Firmware archive"));
  return packages;
}
async function askBackupChoice(packages,sd){
  $("installSummary").innerHTML=`<b>${packages.length} package${packages.length===1?"":"s"}</b><span>${escapeHtml(sd)}</span>`;
  const dialog=$("backupDialog");dialog.showModal();
  return new Promise(resolve=>dialog.addEventListener("close",()=>resolve(dialog.returnValue),{once:true}));
}
async function startInstall(){
  const sd=$("sdSelect").value;if(!sd){await showMessage("Select an SD card first.","SD card required");return}
  let packages;try{packages=collectPackages()}catch(error){await showMessage(error.message,"Package required");return}
  if(!packages.length){await showMessage("Select at least one package.","Package required");return}
  const choice=await askBackupChoice(packages,sd);if(choice==="cancel"||!choice)return;
  await submitJob("/api/install",{sd_root:sd,packages,create_backup:choice==="backup"},"update");
}
async function startHomebrewInstall(){
  const sd=$("sdSelect").value;if(!sd){await showMessage("Select an SD card first.","SD card required");return}
  let pkg;try{pkg=homebrewPackage()}catch(error){await showMessage(error.message,"Homebrew app required");return}
  const choice=await askBackupChoice([pkg],sd);if(choice==="cancel"||!choice)return;
  await submitJob("/api/install",{sd_root:sd,packages:[pkg],create_backup:choice==="backup"},"homebrew");
}
async function startMacosCleanup(){
  const sd=$("sdSelect").value;if(!sd){await showMessage("Select an SD card first.","SD card required");return}
  if(!await askConfirmation({title:"Scan and clean this SD card?",message:`Every folder on ${sd} will be scanned. Only Finder metadata files (.DS_Store and ._*) are removed; games, save data, and other regular files are left untouched. A restorable backup is created only if metadata files are found.`,confirmLabel:"Scan and clean"}))return;
  await submitJob("/api/sd/macos-cleanup",{sd_root:sd},"macos_cleanup");
}
async function submitJob(url,body,purpose){
  $("installBtn").disabled=true;$("installHomebrewBtn").disabled=true;$("macosCleanupBtn").disabled=true;$("logBox").textContent="Starting…";updateProgress(0);setState("Starting","running");$("backupText").textContent="";
  try{const data=await api(url,jsonOptions(body));activeJob=data.job_id;jobPurpose=purpose;location.hash=purpose==="homebrew"?"homebrew":purpose==="macos_cleanup"?"cleaner":"updater";pollJob()}
  catch(error){setState("Error","error");$("logBox").textContent+=`\nERROR: ${error.message}`;$("installBtn").disabled=false;$("installHomebrewBtn").disabled=false;$("macosCleanupBtn").disabled=false;await showMessage(error.message,"Operation could not start")}
}
async function pollJob(){
  if(!activeJob)return;
  try{
    const job=await api(`/api/jobs/${activeJob}`);updateProgress(job.percent||0);$("logBox").textContent=(job.logs||[]).join("\n")||"Waiting…";$("logBox").scrollTop=$("logBox").scrollHeight;$("backupText").textContent=job.backup?`Backup: ${job.backup}`:"";
    if(job.state==="done"){
      setState("Done","done");$("installBtn").disabled=false;$("installHomebrewBtn").disabled=false;$("macosCleanupBtn").disabled=false;activeJob=null;await loadBackups();
      const removed=job.result?.removed_metadata_files;
      await showMessage(jobPurpose==="restore"?"Backup restored. A safety backup was created before the restore.":jobPurpose==="macos_cleanup"?`SD-card scan complete. Removed ${removed??0} macOS metadata file${removed===1?"":"s"}. Eject the SD card in Finder before removing it.`:jobPurpose==="homebrew"?"Homebrew app installed. Eject the SD card in Finder before removing it.":"Update complete. Eject the SD card in Finder before removing it.","Operation complete");return;
    }
    if(job.state==="error"){setState("Error","error");$("installBtn").disabled=false;$("installHomebrewBtn").disabled=false;$("macosCleanupBtn").disabled=false;activeJob=null;await loadBackups();await showMessage(`The operation stopped:\n${job.error}`,"Operation stopped");return}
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
      const next=await askForText({title:"Rename backup",message:"Choose a descriptive name for this backup.",label:"Backup name",value:name,submitLabel:"Save name"});if(next===null||next.trim()===name)return;await api(`/api/backups/${encodeURIComponent(id)}/rename`,jsonOptions({name:next.trim()}));await loadBackups();
    }else if(action==="delete"){
      if(!await askConfirmation({title:"Delete backup?",message:`Permanently delete the backup “${name}”? This cannot be undone.`,confirmLabel:"Delete backup",danger:true}))return;await api(`/api/backups/${encodeURIComponent(id)}`,{method:"DELETE"});await loadBackups();
    }else{
      const sd=$("sdSelect").value;if(!sd){await showMessage("Select the SD card you want to restore to first.","SD card required");return}
      if(!await askConfirmation({title:"Restore backup?",message:`Restore “${name}” to ${sd}? Files replaced by the update will be restored, and files introduced by that update will be removed. A safety backup of the current state will be created first.`,confirmLabel:"Restore backup"}))return;
      await submitJob(`/api/backups/${encodeURIComponent(id)}/restore`,{sd_root:sd},"restore");
    }
  }catch(error){await showMessage(error.message,"Backup action failed")}
}
async function openBackups(){try{await api("/api/backups/open",{method:"POST"})}catch(error){await showMessage(error.message,"Could not open backups")}}
async function quitApp(){
  if(activeJob){await showMessage("Wait for the current operation to finish before quitting.","Operation in progress");return}if(!await askConfirmation({title:"Quit Switch SD Updater?",message:"The local server will stop and this browser page will no longer be available.",confirmLabel:"Quit app",danger:true}))return;
  try{await api("/api/shutdown",{method:"POST"});setState("Stopped","idle");$("healthDot").style.background="var(--muted)";$("healthText").textContent="server stopped";$("quitBtn").disabled=true;$("installBtn").disabled=true;$("installHomebrewBtn").disabled=true;$("macosCleanupBtn").disabled=true}catch(error){await showMessage(`Could not quit the app: ${error.message}`,"Could not quit")}
}

// RCM Injector. The payload construction and USB sequence are adapted from
// WebRCM (MIT): https://github.com/reubenjds/webrcm
const RCM_PACKET_SIZE=0x1000;
const RCM_LENGTH=0x30298;
const RCM_PAYLOAD_ADDRESS=0x40010000;
const RCM_INTERMEZZO_LOCATION=0x4001f000;
const RCM_PAYLOAD_START_OFFSET=0x2a8;
const RCM_VULNERABILITY_LENGTH=0x7000;
const RCM_INTERMEZZO=new Uint8Array([
  0x44,0x00,0x9f,0xe5,0x01,0x11,0xa0,0xe3,0x40,0x20,0x9f,0xe5,0x00,0x20,0x42,0xe0,
  0x08,0x00,0x00,0xeb,0x01,0x01,0xa0,0xe3,0x10,0xff,0x2f,0xe1,0x00,0x00,0xa0,0xe1,
  0x2c,0x00,0x9f,0xe5,0x2c,0x10,0x9f,0xe5,0x02,0x28,0xa0,0xe3,0x01,0x00,0x00,0xeb,
  0x20,0x00,0x9f,0xe5,0x10,0xff,0x2f,0xe1,0x04,0x30,0x90,0xe4,0x04,0x30,0x81,0xe4,
  0x04,0x20,0x52,0xe2,0xfb,0xff,0xff,0x1a,0x1e,0xff,0x2f,0xe1,0x20,0xf0,0x01,0x40,
  0x5c,0xf0,0x01,0x40,0x00,0x00,0x02,0x40,0x00,0x00,0x01,0x40,
]);
let rcmCustomFile=null;
let rcmSending=false;

function rcmSource(){return document.querySelector('input[name="rcmSource"]:checked')?.value||"hekate"}
function rcmLog(message){
  const box=$("rcmLogBox");const stamp=new Date().toLocaleTimeString();
  const lines=(box.textContent==="Ready. Choose a payload, connect the Switch in RCM mode, then launch."?[]:box.textContent.split("\n"));
  lines.push(`[${stamp}] ${message}`);box.textContent=lines.slice(-300).join("\n");box.scrollTop=box.scrollHeight;
}
function rcmWebUsbAvailable(){return window.isSecureContext&&!!navigator.usb}
function updateRcmBrowserStatus(){
  const supported=rcmWebUsbAvailable();const badge=$("rcmBrowserStatus");const warning=$("rcmBrowserWarning");
  badge.textContent=supported?"WebUSB ready":"Chrome or Edge required";badge.classList.toggle("unsupported",!supported);warning.hidden=supported;
  $("rcmLaunchBtn").disabled=!supported||rcmSending;
}
function populateRcmSelect(selectId,data,assetMatcher,emptyText){
  const select=$(selectId);const previous=select.value;select.innerHTML="";
  const rows=[];
  for(const release of data?.releases||[]){
    for(const asset of release.assets||[]){if(assetMatcher(asset))rows.push({release,asset})}
  }
  if(!rows.length){const option=document.createElement("option");option.value="";option.textContent=emptyText;select.appendChild(option);return}
  for(const {release,asset} of rows){
    const option=document.createElement("option");option.value=asset.url;option.textContent=`${release.tag} — ${asset.name} (${fmtBytes(asset.size)})`;select.appendChild(option);
  }
  if([...select.options].some(option=>option.value===previous))select.value=previous;
}
function populateRcmPayloadChoices(){
  populateRcmSelect("rcmHekateAsset",hekateData,asset=>/^hekate_ctcaer_.*\.bin$/i.test(asset.name),"No Hekate .bin payloads found. Load releases again.");
  populateRcmSelect("rcmFuseeAsset",atmosData,asset=>asset.name.toLowerCase()==="fusee.bin","No fusee.bin payloads found. Load releases again.");
}
function updateRcmSourcePanels(){
  const source=rcmSource();
  $("rcmHekatePanel").hidden=source!=="hekate";$("rcmFuseePanel").hidden=source!=="fusee";$("rcmCustomPanel").hidden=source!=="custom";
}
function setRcmCustomFile(file){
  if(!file)return;
  if(!/\.bin$/i.test(file.name)){void showMessage("Choose a .bin payload file.","Unsupported file");return}
  if(file.size>16*1024*1024){void showMessage("The payload is larger than 16 MB.","Payload too large");return}
  rcmCustomFile=file;$("rcmFileStatus").textContent=`${file.name} • ${fmtBytes(file.size)}`;document.querySelector('input[name="rcmSource"][value="custom"]').checked=true;updateRcmSourcePanels();
}
async function selectedRcmPayload(){
  const source=rcmSource();
  if(source==="custom"){
    if(!rcmCustomFile)throw new Error("Choose a custom .bin payload first.");
    rcmLog(`Loading ${rcmCustomFile.name}…`);return new Uint8Array(await rcmCustomFile.arrayBuffer());
  }
  const select=$(source==="hekate"?"rcmHekateAsset":"rcmFuseeAsset");
  if(!select.value)throw new Error("No official payload is selected. Refresh the releases and try again.");
  rcmLog(`Downloading ${select.selectedOptions[0].textContent.split(" — ").slice(0,2).join(" — ")}…`);
  const response=await fetch(`/api/rcm/payload?url=${encodeURIComponent(select.value)}`);
  if(!response.ok){let message=`HTTP ${response.status}`;try{message=(await response.json()).error||message}catch{}throw new Error(message)}
  return new Uint8Array(await response.arrayBuffer());
}
function createRcmPayload(payload){
  const repeats=(RCM_INTERMEZZO_LOCATION-RCM_PAYLOAD_ADDRESS)/4;
  const size=Math.ceil((RCM_PAYLOAD_START_OFFSET+4*repeats+0x1000+payload.byteLength)/RCM_PACKET_SIZE)*RCM_PACKET_SIZE;
  const rcmPayload=new Uint8Array(size);const view=new DataView(rcmPayload.buffer);
  view.setUint32(0,RCM_LENGTH,true);
  for(let i=0;i<repeats;i++)view.setUint32(RCM_PAYLOAD_START_OFFSET+i*4,RCM_INTERMEZZO_LOCATION,true);
  rcmPayload.set(RCM_INTERMEZZO,RCM_PAYLOAD_START_OFFSET+4*repeats);
  rcmPayload.set(payload,RCM_PAYLOAD_START_OFFSET+4*repeats+0x1000);
  return rcmPayload;
}
async function sendRcmPayload(device,payload){
  await device.open();rcmLog(`Connected to ${device.manufacturerName||"NVIDIA"} ${device.productName||"APX"}.`);
  await device.claimInterface(0);const id=await device.transferIn(1,16);
  if(id.data){const bytes=[];for(let i=0;i<id.data.byteLength;i++)bytes.push(id.data.getUint8(i).toString(16).padStart(2,"0"));rcmLog(`Device ID: ${bytes.join("")}`)}
  const data=createRcmPayload(payload);rcmLog(`Sending ${fmtBytes(data.byteLength)}…`);
  let offset=0;let writes=0;
  while(offset<data.length){const chunk=data.slice(offset,offset+Math.min(RCM_PACKET_SIZE,data.length-offset));await device.transferOut(1,chunk);offset+=chunk.length;writes++;
    if(writes%16===0)rcmLog(`Sending payload… ${Math.round(offset/data.length*100)}%`)}
  if(writes%2!==1){rcmLog("Switching to the higher buffer…");await device.transferOut(1,new Uint8Array(RCM_PACKET_SIZE))}
  rcmLog("Triggering payload…");
  const trigger=device.controlTransferIn({requestType:"standard",recipient:"interface",request:0,value:0,index:0},RCM_VULNERABILITY_LENGTH);
  await Promise.race([trigger,new Promise(resolve=>setTimeout(resolve,1000))]).catch(()=>{});
}
async function launchRcmPayload(){
  if(!rcmWebUsbAvailable())return;
  if(rcmSending)return;rcmSending=true;const button=$("rcmLaunchBtn");button.disabled=true;button.classList.add("sending");button.textContent="Connecting…";
  let device;
  try{
    rcmLog("Choose the APX device in the browser prompt.");
    device=await navigator.usb.requestDevice({filters:[{vendorId:0x0955}]});
    button.textContent="Loading payload…";const payload=await selectedRcmPayload();rcmLog(`Payload loaded (${fmtBytes(payload.byteLength)}).`);
    button.textContent="Sending payload…";await sendRcmPayload(device,payload);rcmLog("Success. The Switch should now be running the selected payload.");button.textContent="Payload launched";
  }catch(error){const message=error?.message||"Unknown error";rcmLog(`ERROR: ${message}`);button.textContent="Launch payload";
  }finally{
    try{await device?.close()}catch{}rcmSending=false;button.classList.remove("sending");updateRcmBrowserStatus();
  }
}
function initRcm(){
  updateRcmBrowserStatus();populateRcmPayloadChoices();
  document.querySelectorAll('input[name="rcmSource"]').forEach(input=>input.onchange=updateRcmSourcePanels);updateRcmSourcePanels();
  $("rcmBrowse").onclick=()=>$("rcmFileInput").click();$("rcmFileInput").onchange=event=>setRcmCustomFile(event.target.files[0]);
  const zone=document.querySelector("[data-rcm-upload]");["dragenter","dragover"].forEach(name=>zone.addEventListener(name,event=>{event.preventDefault();zone.classList.add("drag")}));
  ["dragleave","drop"].forEach(name=>zone.addEventListener(name,event=>{event.preventDefault();zone.classList.remove("drag")}));zone.addEventListener("drop",event=>setRcmCustomFile(event.dataTransfer.files[0]));
  $("rcmLaunchBtn").onclick=launchRcmPayload;$("clearRcmLog").onclick=()=>{$("rcmLogBox").textContent="Ready. Choose a payload, connect the Switch in RCM mode, then launch."};
}

async function init(){
  showCurrentPage();
  window.addEventListener("hashchange",()=>{showCurrentPage();window.scrollTo({top:0,behavior:"auto"})});
  try{const health=await api("/api/health");$("healthDot").style.background="var(--accent)";$("healthText").textContent=`${health.standalone?"standalone app":"local server"} ${health.version}`}catch{$("healthDot").style.background="var(--danger)";$("healthText").textContent="server unavailable"}
  $("refreshVolumes").onclick=loadVolumes;$("sdSelect").onchange=updateSdInfo;$("loadAtmos").onclick=()=>loadReleases("atmosphere");$("loadHekate").onclick=()=>loadReleases("hekate");$("loadHomebrew").onclick=()=>loadReleases("homebrew");$("installBtn").onclick=startInstall;$("installHomebrewBtn").onclick=startHomebrewInstall;$("macosCleanupBtn").onclick=startMacosCleanup;$("quitBtn").onclick=quitApp;
  $("refreshBackups").onclick=loadBackups;$("openBackups").onclick=openBackups;$("backupList").onclick=backupAction;
  ["atmos","hekate","homebrew"].forEach(kind=>document.querySelectorAll(`input[name="${kind}Source"]`).forEach(input=>input.onchange=()=>updateSourcePanels(kind)));
  $("homebrewAsset").onchange=updateHomebrewNroOptions;$("homebrewDirectUrl").oninput=updateHomebrewNroOptions;
  initDropZones();["atmos","hekate","homebrew"].forEach(updateSourcePanels);initRcm();
  await Promise.all([loadVolumes(),loadBackups(),loadReleases("atmosphere"),loadReleases("hekate")]);
}
init();
