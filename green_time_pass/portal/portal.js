const $=id=>document.getElementById(id)
const view=$('view')
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;').replaceAll('>','&gt;')
const money=n=>n.toLocaleString('vi-VN')+' ₩'
const roles={manager:'Quản lý',facilities:'Kỹ thuật',reception:'Lễ tân',pool:'Nhân viên hồ'}
const states={reserved:'Giữ chỗ',cancelled:'Đã hủy',paid:'Đã thu tiền',expired:'Hết hạn',paid_expired:'Đã thu · hết hạn',used:'Đã vào hồ',refund_due:'Chờ hoàn tiền',refunded:'Đã hoàn tiền'}
const sections={manager:['Tổng quan','Phòng','Giao dịch','Báo cáo','Nhật ký','Nhân sự'],facilities:['Kỹ thuật'],reception:['Phòng','Giao dịch'],pool:['Giao dịch']}
const link=location.hash.slice(1).split('/')
let account,day,date,tab,users,setup=false
const msg=t=>$('notice').textContent=t
const btn=(key,label,cls='')=>`<button type="button" data-action="${key}" class="${cls}">${label}</button>`
const submit=t=>`<button class="primary">${t}</button>`
const form=(id,title,body,text)=>`<article><h2>${title}</h2><form id="${id}">${body}${submit(text)}</form></article>`
const fields=(map,obj={},optional=[])=>`<div class="fields">${Object.entries(map).map(([k,v])=>`<label>${v}<input type="number" min="0" step="any" name="${k}" value="${esc(obj[k])}" ${optional.includes(k)?'':'required'}></label>`).join('')}</div>`
const creds=`<label>Tên đăng nhập<input name="name" autocomplete="username" pattern="[A-Za-z0-9_.\-]{3,40}" required></label>
<label>Mật khẩu · ít nhất 12 ký tự<input name="password" type="password" minlength="12" maxlength="128" required></label>`
const cover=`<section class="cover"><small>JUNGMUN &nbsp; / &nbsp; JEJU</small><h1>Green Time<br>Pass</h1>
<svg viewBox="0 0 540 270" aria-hidden="true"><circle cx="397" cy="94" r="59" fill="#ffd792"/>
<path d="M0 190L140 78Q160 62 177 77L365 181H540V270H0" fill="#429b83"/>
<path d="M0 142Q230 214 540 100V270H0" fill="#55bba6"/>
<path d="M0 202Q360 122 540 202V270H0" fill="#94e4cd"/>
<g stroke="#edfff9" stroke-width="3"><path d="M80 226h145m125 13h80m-40-43h79M50 251h95m121-61h42"/>
<path fill="none" stroke-width="8" d="M216 242V127a18 18 0 0 1 36 0m34 115V127a18 18 0 0 1 36 0m-106 21h70m-70 28h70m-70 28h70"/></g></svg></section>`
async function api(path,data){
 const r=await fetch('/api/'+path,{method:data?'POST':'GET',headers:{'X-Pass':'1','Content-Type':'application/json'},body:JSON.stringify(data)})
 const result=await r.json()
 if(!r.ok){
   if(r.status===401&&account)location.reload()
   throw Error(typeof result.detail==='string'?result.detail:'Kiểm tra dữ liệu, định dạng và các trường bắt buộc.')
 }
 return result
}
async function start(){
 if(link.length===2)return guest()
 try{account=await api('session')}catch{account=null}
 if(!account||account.setup){
  setup=!!account?.setup
  view.innerHTML=`<div class="login">${cover}${form('login',setup?'Tạo tài khoản quản lý':'Đăng nhập',`<p>${setup?'Khởi tạo lần đầu trên máy chủ. Hãy lưu thông tin đăng nhập của bạn.':'Cổng vận hành dành cho nhân viên resort.'}</p>`+creds,setup?'Khởi tạo và đăng nhập':'Đăng nhập')}</div>`
  account=null
  return
 }
 $('identity').textContent=roles[account.role]+' · '+account.name
 $('actions').innerHTML=btn('logout','Đăng xuất')
 date=await api('today')
 tab=sections[account.role][0]
 await refresh()
}
function summary(){
 const e=day.energy,c=day.settings
 return `<article><h2>Điện dư & gia nhiệt</h2>
 <p>${e?esc(e.source)+' · '+e.start+'h – '+e.end+'h':'Chưa có tín hiệu'}</p>
 ${e?`<small>Cập nhật ${esc(e.updated)}<br>Hết hiệu lực ${esc(e.expires)}</small>`:''}
 <div class="metric">${c.approved_kwh} / ${day.limit} kWh</div>
 <p>Kế hoạch đã nhập / tối đa khả thi · ${day.review?'Cần rà soát':c.signal==='active'?'Tín hiệu còn hạn':'Chưa duyệt'}</p>
 <p>Quản lý ${c.manager?'đã duyệt':'chưa duyệt'} · ${day.capacity} chỗ khả dụng trước phân nhóm</p>
 ${account.role==='manager'&&!day.closed?btn('close','Đóng hồ khẩn cấp','danger'):''}</article>`
}
function overview(){
 const c=day.settings
 return `<div class="grid">${form('capacity','Hạn mức trong ngày',fields({pool:'Sức chứa hồ',existing:'Đã đặt',held:'Giữ cho khách thường',lockers:'Tủ còn trống',bags:'Suất gửi hành lý'},c)+
 `<label><input name="manager" type="checkbox" ${c.manager?'checked':''}> Duyệt giá 28.000 / 40.000 ₩, nhân sự và hạn mức</label><p>Phân bổ đều cho hai nhóm. Nếu khách đã đặt vượt hạn mức mới, hệ thống tự ngừng bán.</p>`,'Lưu hạn mức')}${summary()}</div>`
}
function energy(){
 const e=day.energy||{}
 return `<div class="grid">${form('energy','Duyệt lịch gia nhiệt',`<label>Nguồn dự báo<input name="source" required value="${esc(e.source)}"></label>
 <label>Hết hiệu lực (KST)<input type="datetime-local" name="expires" value="${e.expires?.slice(0,16)||date+'T11:00'}" required></label>`
 +fields({start:'Giờ bắt đầu',end:'Giờ kết thúc',spare_kw:'Công suất dư (kW)',tank_kwh:'Dung lượng trống (kWh)',demand_kwh:'Nhu cầu tối (kWh)',approved_kwh:'Duyệt (kWh)'},{start:12,end:14,...e,...day.settings})+
 '<p>Giới hạn bình 40 kW. Chỉ tính thời gian trùng 12:00 – 14:00.</p>','Duyệt kế hoạch')}<div>${summary()}${btn('withdraw','Rút tín hiệu','danger')}</div></div>`
}
function rooms(){
 const list=Object.keys(day.links).sort()
 if(!list.length)return form('roster','Phòng trả trong ngày',`<p>Nhập mỗi phòng một dòng hoặc dán CSV không tiêu đề theo thứ tự mã phòng, đã bao gồm hồ (0/1), đã mua vé (0/1). Nếu chỉ nhập mã phòng, bạn xác nhận phòng đủ điều kiện. Danh sách được phân nhóm một lần.</p>
 <textarea name="rooms" placeholder="101,0,0&#10;102,1,0&#10;103,0,1" required></textarea>`,'Xác nhận và chia nhóm')
 return `<article><h2>${list.length} phòng đủ điều kiện</h2><p>Liên kết riêng cho từng phòng. Chỉ gửi cho đúng khách. ${['localhost','127.0.0.1'].includes(location.hostname)?'Liên kết nội bộ chỉ dùng được trên máy này.':''}</p>
 ${list.map(r=>`<div class="row">Phòng ${r} · ${money(day.prices[r])} <a target="_blank" rel="noopener" href="/#${date}/${day.links[r]}">Mở vé</a>${btn('copy-'+r,'Sao chép liên kết')}</div>`).join('')}</article>`
}
function desk(){
 return `<article><h2>Vé trong ngày</h2>${day.tickets.map((t,i)=>{
 const n=i+1,role=account.role
 const pay=role==='pool'&&t.status==='reserved'
 const enter=role==='pool'&&t.status==='paid'
 const refund=role==='manager'&&t.status==='refund_due'
 return `<div class="row"><b>#${n} · Phòng ${t.room}</b>${t.size} khách · ${money(t.price*t.size)} · ${states[t.status]} ${t.entered||''}
 ${t.pay?' · Biên nhận '+esc(t.pay):''} ${t.refund?' · Hoàn '+esc(t.refund):''}
 ${pay||refund||enter?`<form class="row" id="desk-${n}-${enter?'enter':pay?'pay':'refund'}"><input name="${enter?'code':'reference'}" required placeholder="${enter?'Quét hoặc nhập mã QR':'Mã biên nhận tại quầy'}">${enter?btn('scan-'+n,'Camera'):''}${submit(enter?'Cho vào hồ':pay?'Ghi nhận đã thu':'Xác nhận đã hoàn')}</form>`:''}
 ${role!=='pool'&&day.notices.includes(t.room)&&t.status!=='expired'?btn('notify-'+n,'Đã liên hệ khách'):''}</div>`
 }).join('')||'<p>Chưa phát sinh vé.</p>'}</article>`
}
function report(){
 const m=day.readings
 const contribution=p=>day.tickets.filter(t=>t.price===p).reduce((total,t)=>total+t.size*(
  (['paid','used','paid_expired'].includes(t.status)?p:0)-(t.entered?m.variable:0)),0)
 return `<div class="grid">${form('readings','Đối soát cuối ngày',fields({midday:'Trưa (kWh)',evening:'Tối (kWh)',base_midday:'Trưa đối chứng',base_evening:'Tối đối chứng',total:'Tổng ngày (kWh)',variable:'Biến phí / khách (₩)',extra:'Chi phí thêm (₩)'},m||{},['midday','evening','base_midday','base_evening','total']),'Lưu số đo')}
 <article><h2>${money(day.revenue)} đã thu ròng</h2><p>Đã hoàn ${money(day.refunds)} · Cần hoàn ${money(day.refund_due)}</p>
 ${m?'<p>Chênh lệch đóng góp từ vé sau chi phí thêm (ưu đãi trừ giá thường, chưa gồm ăn uống) · '+money(contribution(28000)-contribution(40000)-m.extra)+'</p>':''}
 <p>Chuyển tải ${day.shift===null?'chưa đủ số đo':day.shift+' kWh'}</p>
 ${[28000,40000].map(p=>{
 const ids=Object.keys(day.prices).filter(r=>day.prices[r]===p)
 const answers=ids.map(r=>day.responses[r]).filter(v=>v!=null)
 const n=day.tickets.filter(t=>t.price===p&&t.entered).reduce((a,t)=>a+t.size,0)
 return `<h3>${money(p)} · ${ids.length} phòng</h3><p>${n} lượt vào · ${answers.length} phản hồi ${answers.length?' · Trung bình '+Math.round(answers.reduce((a,b)=>a+b,0)/answers.length)+' phút':''}</p>`
 }).join('')}<a href="/api/export/${date}">Tải CSV theo ngày</a></article></div>`
}
function staff(){
 return `<div class="grid">${form('users','Thêm nhân viên',creds+`<label>Vai trò<select name="role">${Object.entries(roles).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label>`,'Tạo tài khoản')}
 <article><h2>Phân quyền</h2>${users.map(u=>`<div class="row">${esc(u.name)} · ${roles[u.role]} ${!u.enabled?'Đã khóa':u.name===account.name?'':btn('disable-'+u.name,'Khóa')}</div>`).join('')}</article></div>`
}
function historyView(){
 return `<article><h2>80 thay đổi gần nhất</h2>${day.log.map(l=>`<details><summary>${l.time} · ${esc(l.actor)} · ${esc(l.event)}</summary>${esc(l.detail)}</details>`).join('')}</article>`
}
async function refresh(){
 const key=date
 const data=await api('day/'+key)
 if(date!==key)return
 day=data
 if(tab==='Nhân sự')users=await api('users')
 const render={'Tổng quan':overview,'Kỹ thuật':energy,'Phòng':rooms,'Báo cáo':report,'Giao dịch':desk,'Nhật ký':historyView,'Nhân sự':staff}
 const stats=[['Mở bán',day.reasons.length?'Tạm ngưng':'Đang bán'],['Còn ưu đãi',day.left[28000]],['Còn giá thường',day.left[40000]],['Lượt vào',day.admissions]]
 view.innerHTML=`<div class="bar"><h2>Green Time Pass</h2><label>Ngày vận hành · KST <input type="date" id="date" value="${date}"></label>${btn('refresh','Cập nhật ↻')}</div>
 <div class="stats">${stats.map(([k,v])=>`<article><small>${k}</small><div class="metric">${v}</div></article>`).join('')}</div>
 ${day.reasons.length?`<p class="warn">${day.reasons.join(' ')}</p>`:''}
 <nav>${sections[account.role].map(t=>btn('tab-'+t,t,t===tab?'active':'')).join('')}</nav>${render[tab]()}`
}
async function guest(values={}){
 const [key,token]=link
 const g=await api('guest',{day:key,token,...values})
 const t=g.ticket
 const booking=form('reserve','Đặt chỗ đến 10:30',`<label>Số khách<select name="size"><option>1</option>${g.left>=2?'<option>2</option>':''}</select></label>`,'Xác nhận giữ chỗ')
 view.innerHTML=`<div class="guest"><section class="cover"><small>JUNGMUN · ${esc(key)} · KST</small><h1>Green Time Pass</h1>Phòng ${g.room} · 12:00 – 14:00</section>
 <article><h2>Hồ bơi nước ấm</h2><div class="metric">${money(g.price)} / khách</div>
 <p>Trả phòng lúc 11:00, gửi hành lý tại lễ tân. Vé gồm phòng tắm và phòng thay đồ. Thanh toán tại hồ từ 12:00. Hủy miễn phí trước khi trả tiền. Vào hồ trước 12:15 để vé không hết hạn.</p>
 ${g.closed?'<p class="warn">Hồ đã đóng. Liên hệ lễ tân để được hỗ trợ hoàn tiền.</p>':''}
 ${t?`<h2>${states[t.status]} · ${money(t.size*g.price)}</h2><p>${t.size} khách</p>
 ${t.qr?`<img alt="QR vào hồ" src="data:image/png;base64,${t.qr}"><code>${t.code}</code>`:''}
 ${t.status==='reserved'?btn('cancel','Hủy vé'):''}`:''}${btn('guest','Cập nhật trạng thái')}</article>
 ${(!t||t.status==='cancelled')&&!g.closed?(g.reasons.length||!g.left?'<article>Hiện không nhận thêm đặt chỗ.</article>':booking):''}
 ${g.time>='11:00'&&!g.surveyed?form('survey','Khảo sát khi rời resort',fields({minutes:'Số phút từ lúc trả phòng đến lúc rời resort'}),'Gửi phản hồi'):''}</div>`
}
const update=(event,data)=>api('day/'+day.date+'/'+event+'?version='+day.version,data)
async function run(fn){
 msg('')
 try{await fn()}catch(e){msg(e.message)}
}
document.addEventListener('submit',e=>{
 e.preventDefault()
 const f=e.target,id=f.id,data=Object.fromEntries(new FormData(f))
 run(async()=>{
 if(id==='login'){
   if(setup){await api('setup',data);setup=false}
   await api('login',data);return start()
 }
 if(['reserve','survey'].includes(id))return guest({action:id,...data})
 if(id==='users')await api('users',data)
 else if(id==='roster'){
   const list=data.rooms.trim().split(/\r?\n/).map(line=>{
    const [room,a='0',b='0',extra]=line.split(',').map(v=>v.trim())
    if(extra!==undefined||![a,b].every(v=>['0','1'].includes(v)))throw Error('Dòng không hợp lệ: '+line)
    return {room,included:a==='1',purchased:b==='1'}
   })
   if(!confirm('Chốt danh sách và chia nhóm một lần?'))return
   await update(id,{rooms:list})
 }else if(id.startsWith('desk-')){
   const [,number,action]=id.split('-')
   await update('desk',{number,action,...data})
 }else{
   if(id==='capacity')data.manager=!!data.manager
   for(const k of Object.keys(data))if(data[k]==='')data[k]=null
   await update(id,data)
 }
 await refresh();msg('Đã lưu.')
 })
})
document.addEventListener('change',e=>{
 if(e.target.id==='date'&&e.target.value){date=e.target.value;run(refresh)}
})
document.addEventListener('click',e=>{
 const k=e.target.dataset.action
 if(!k)return
 run(async()=>{
 if(k.startsWith('scan-'))return scan($('desk-'+k.slice(5)+'-enter').elements.code)
 if(k==='logout'){await api('logout',{});return location.reload()}
 if(k==='guest')return guest()
 if(k==='cancel')return confirm('Hủy đặt chỗ?')&&guest({action:'cancel'})
 if(k.startsWith('tab-'))tab=k.slice(4)
 if(k.startsWith('disable-')&&confirm('Khóa tài khoản này?'))await api('users/'+k.slice(8)+'/disable',{})
 if(k.startsWith('copy-')){
   await navigator.clipboard.writeText(location.origin+'/#'+date+'/'+day.links[k.slice(5)])
   return msg('Đã sao chép liên kết.')
 }
 if(k.startsWith('notify-'))await update('desk',{number:k.slice(7),action:'notify'})
 if(['close','withdraw'].includes(k)){
   if(!confirm(k==='close'?'Đóng hồ, hủy vé và tạo danh sách hoàn tiền? Thao tác không thể đảo ngược.':'Ngừng bán và rà soát lịch gia nhiệt?'))return
   await update(k,{})
 }
 await refresh()
 })
})
async function scan(input){
 if(!window.BarcodeDetector||!navigator.mediaDevices)throw Error('Trình duyệt chưa hỗ trợ quét QR. Dùng máy quét hoặc nhập mã.')
 const detector=new BarcodeDetector({formats:['qr_code']})
 const dialog=document.createElement('dialog')
 dialog.innerHTML='<video playsinline muted width="280"></video><br><button>Đóng camera</button>'
 const video=dialog.querySelector('video')
 const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}})
 try{
  document.body.append(dialog)
  dialog.querySelector('button').onclick=()=>dialog.close()
  dialog.showModal()
  video.srcObject=stream
  await video.play()
  while(dialog.open){
   const [result]=await detector.detect(video)
   if(result){
    if(!/^[a-f0-9]{24}$/.test(result.rawValue))throw Error('QR không đúng định dạng vé.')
    input.value=result.rawValue
    break
   }
   await new Promise(done=>setTimeout(done,180))
  }
 }finally{
  stream.getTracks().forEach(track=>track.stop())
  dialog.remove()
 }
}
window.addEventListener('hashchange',()=>location.reload())
run(start)
