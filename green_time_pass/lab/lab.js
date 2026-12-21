const $=id=>document.getElementById(id)
const money=n=>n.toLocaleString('vi-VN')+' ₩'
let s,room
const button=(event,text,cls='')=>`<button data-event="${event}" class="${cls}">${text}</button>`
const labels={reserved:'Đã giữ chỗ',used:'Đã vào hồ',paid:'Đã thu tiền',refunded:'Đã hoàn tiền',expired:'Vé hết hạn',paid_expired:'Đã thu · hết hạn',cancelled:'Đã hủy'}
const payments={pay:'Thu tiền',decline:'Thẻ bị từ chối',refund:'Hoàn tiền'}
function render(){
 const t=s.tickets.findLast(t=>t.room===room)
 const price=s.prices[room]
 const left=s.left[price]
 const done=!!s.readings
 const morning=s.time==='09:00'
 const noon=s.time==='12:00'
 const options=Object.keys(s.prices).sort().map(r=>{
  const last=s.tickets.findLast(t=>t.room===r)
  return `<option value="${r}" ${r===room?'selected':''}>${r} · ${money(s.prices[r])} ${last?' · '+labels[last.status]:''}</option>`
 }).join('')
 const ticket=t?`<p><b>${labels[t.status]}</b> · ${t.size} khách · ${money(t.size*price)}</p>
 ${['reserved','paid'].includes(t.status)?`<img alt="QR vé mô phỏng" src="/api/qr/${t.code}"><code>${t.code}</code>`:''}
 ${t.status==='reserved'?button('cancel','Hủy đặt vé'):''}
 ${noon&&t.status==='reserved'?button('pay','Thanh toán thành công','primary')+button('decline','Thử thẻ bị từ chối'):''}
 ${noon&&t.status==='paid'?button('enter','Quét QR và vào hồ','primary'):''}`: ''
 const book=(!t||t.status==='cancelled')&&!s.reasons.length&&left>0?
 `<label>Số khách <select id="size"><option>1</option>${left>=2?'<option>2</option>':''}</select></label> ${button('reserve','Đặt vé','primary')}`:''
 const stats=[['Giờ Jeju',s.time],['Còn chỗ',s.left[28000]+s.left[40000]+' / 24'],['Đã vào hồ',s.admissions+' khách'],['Thu ròng',money(s.revenue)]]
 $('view').innerHTML=`<div class="stats">${stats.map(([k,v])=>`<article><small>${k}</small><div class="metric">${v}</div></article>`).join('')}</div>
 <div class="bar"><b>${s.closed?'Hồ đã đóng':done?'Đã kết ngày':morning?(s.review?'Tạm dừng bán':'09:00 · Mở bán đến 10:30'):noon?'12:00 · Thu tiền trước 12:15':'12:15 · Hết hạn nhận vé'}</b>
 <div>${morning?button('noon','Chuyển tới 12:00 →'):''}
 ${noon&&!s.closed?button('expire','Chuyển tới 12:15'):''}
 ${!morning&&!done?button('report','Kết ngày lúc 22:00','primary'):''}</div></div>
 ${s.review?'<p class="warn">Tín hiệu bị rút. Giữ vé đã đặt và rà soát lại lịch gia nhiệt.</p>':''}
 ${done?report():''}
 <div class="grid"><div>
 <article><h2>Khách và quầy hồ bơi</h2>
 <label>Phòng <select id="room">${options}</select></label>
 <p>Hồ nước ấm 12:00–14:00 · Gửi hành lý tại lễ tân. Thanh toán tại hồ và vào trước 12:15. Hủy miễn phí trước khi trả tiền.</p>
 ${ticket}${book}
 ${!t&&morning&&!left?'<p>Nhóm giá đã hết chỗ.</p>':''}
 ${t?.status==='reserved'&&morning?'<p>Chuyển tới 12:00 để thử thanh toán.</p>':''}</article>
 <article><h2>Hộp thư · Phòng ${room}</h2>
 ${s.messages.filter(m=>m.room===room).reverse().map(m=>`<div class="message"><small>${m.time} · GreenBridge</small>${m.text}</div>`).join('')}</article>
 </div><div><article><h2>Dịch vụ mô phỏng</h2>
 <b>Điện Jeju · ${s.review?'Đã rút':'Dự báo lúc 08:00'}</b>
 <p>Dư điện 12:00–14:00 · Bình 40 kW · Công suất dư 30 kW · Kế hoạch 60 kWh</p>
 ${morning&&!s.closed?(s.review?button('restore','Nhận lại dự báo'):button('withdraw','Rút dự báo')):''}
 <hr><b>Quản lý khách sạn (PMS)</b>
 <p>54 phòng trả hôm nay. Loại 2 phòng đã gồm vé và 2 phòng đã mua. Mỗi nhóm có 25 phòng.</p>
 <div class="row">Ưu đãi · 28.000 ₩ <b>Còn ${s.left[28000]} / 12</b></div>
 <div class="row">Giá thường · 40.000 ₩ <b>Còn ${s.left[40000]} / 12</b></div>
 <p>${s.messages.length} tin trong hộp thư nội bộ, gồm 50 lời mời.</p>
 ${!done&&!s.closed?button('close','Đóng hồ và hoàn tiền','danger'):''}
 </article><article><h2>Sổ giao dịch</h2>
 <p>Đã hoàn ${money(s.refunds)}</p>
 ${s.payments.slice().reverse().map(p=>`<div class="row"><div>${payments[p.action]} · ${p.room}<small><code>${p.ref}</code></small></div><b>${money(p.amount)}</b></div>`).join('')||'<small>Chưa có giao dịch.</small>'}
 </article></div></div>`
 $('room').onchange=e=>{room=e.target.value;render()}
}
function report(){
 const m=s.readings
 return `<article><h2>Kết quả ngày mô phỏng</h2>
 <div class="row">Chênh lệch đóng góp từ vé sau chi phí thêm <b>${money(s.profit)}</b></div>
 <p>Ưu đãi trừ giá thường · Biến phí 8.000 ₩/khách · Chi phí thêm 40.000 ₩ · Chưa gồm ăn uống.</p>
 <div class="row">Điện chuyển tải <b>${s.shift===null?'Thiếu số đo, chưa đánh giá':s.shift+' / 60 kWh · '+Math.round(s.shift/60*100)+'%'}</b></div>
 <p>Trưa ${m.midday} so với 40 kWh · Tối ${m.evening??'—'} so với 80 kWh · Cả ngày ${m.total} kWh.</p>
 <div class="bar"><a href="/api/report.csv">Tải báo cáo CSV</a>${s.shift===null?button('report','Khôi phục số đo'):button('missing','Thử mất dữ liệu công tơ')}</div></article>`
}
async function request(event){
 $('notice').textContent=''
 const code=s?.tickets.findLast(t=>t.room===room)?.code||''
 try{
  const r=await fetch(event?'/api/action':'/api/state',event?{method:'POST',headers:{'Content-Type':'application/json','X-Sandbox':'1'},
   body:JSON.stringify({event,room,version:s.revision,size:Number($('size')?.value||1),code})}:{})
  const result=await r.json()
  if(!r.ok)throw Error(result.detail)
  s=result
  if(!room||event==='reset'||event==='example')room=s.tickets.at(-1)?.room||Object.keys(s.prices).find(r=>s.prices[r]===28000)
  render()
 }catch(e){$('notice').textContent=e.message}
}
document.addEventListener('click',e=>{
 const event=e.target.dataset.event
 if(!event||!s)return
 if(['reset','example'].includes(event)&&s.tickets.length&&!confirm('Thay thế phiên mô phỏng hiện tại?'))return
 if(event==='close'&&!confirm('Đóng hồ và hoàn toàn bộ giao dịch mô phỏng?'))return
 request(event)
})
request()
