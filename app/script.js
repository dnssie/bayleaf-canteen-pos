/* Shared session + Fetch layer. Sign-in, the saved order and all data come from Django (see pos/views.py). */
(() => {
  'use strict';
  const source=document.querySelector('script[data-demo-app]');
  const root=new URL('../',source.src);
  if(!document.querySelector('link[rel~="icon"]')){
    const favicon=document.createElement('link');favicon.rel='icon';favicon.type='image/svg+xml';
    favicon.href=new URL('assets/icons/67ea5.svg',root).href;document.head.append(favicon);
  }
  // Server state injected by Django into every page (signed-in user, menu, saved order).
  const boot=(()=>{try{return JSON.parse(document.getElementById('bayleaf-boot').textContent)||{};}catch{return {};}})();
  const apiBase=new URL('api/',root);
  const csrfToken=()=>{const m=document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);return m?decodeURIComponent(m[1]):'';};
  let unavailable=false;
  function warnStorage(message='Unable to save changes. Please try again or contact the administrator.'){
    unavailable=true;
    const show=()=>{
      const existing=document.querySelector('[data-storage-warning]');
      if(existing){existing.textContent=message;return;}
      const note=document.createElement('p');
      note.className='app-storage-warning';note.dataset.storageWarning='';note.setAttribute('role','status');
      note.textContent=message;
      document.body.append(note);
    };
    if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',show,{once:true});else show();
  }
  function clearWarning(){unavailable=false;document.querySelector('[data-storage-warning]')?.remove();}
  // Fetch helper for every Django call. Resolves with parsed JSON; rejects with Error(message) and .status/.data.
  async function api(path,{method='GET',body,keepSignedIn=false}={}){
    const init={method,credentials:'same-origin',headers:{Accept:'application/json'}};
    if(body!==undefined){init.headers['Content-Type']='application/json';init.body=JSON.stringify(body);}
    if(method!=='GET')init.headers['X-CSRFToken']=csrfToken();
    let response;
    try{response=await fetch(new URL(path,apiBase),init);}
    catch{const error=new Error('Unable to reach the server. Please check the connection and try again.');error.status=0;throw error;}
    let data=null;try{data=await response.json();}catch{}
    if(!response.ok){
      const error=new Error(data?.error||'The request could not be completed. Please try again.');
      error.status=response.status;error.data=data;
      if(response.status===401&&!keepSignedIn&&boot.user)go('index.html',true); // session expired
      throw error;
    }
    return data;
  }
  const emit=(name,detail)=>window.dispatchEvent(new CustomEvent(name,{detail}));
  function session(){const u=boot.user;return u?{role:u.role,username:u.username,name:u.name}:null;}
  function go(relative,replace=false){const target=new URL(relative,root);replace?location.replace(target.href):location.assign(target.href);}
  function home(role,replace=false){go(role==='admin'?'admin/dashboard.html':'cashier/take-order.html',replace);}
  // Sign in through Django. Rejects with Error(message) and .data.state for the login form.
  async function signIn(role,username,password){
    const data=await api('login/',{method:'POST',body:{role,username,password},keepSignedIn:true});
    boot.user=data.user;return data.user;
  }
  async function logout(){
    try{await api('logout/',{method:'POST',keepSignedIn:true});}
    catch{warnStorage('Sign-out could not be confirmed. Please try signing out again.');return;}
    boot.user=null;go('index.html',true);
  }
  // The cashier's unpaid order lives in the Django session. Changes are sent (debounced, strictly in order)
  // and Django answers with the totals it calculated; see the 'bayleaf:order-synced' event.
  let orderCache=boot.order||null,timer=null,dirty=false,chain=Promise.resolve(true);
  function sendOrder(){
    const value=orderCache;
    chain=chain.then(async()=>{
      try{
        const result=value===null?await api('order/clear/',{method:'POST'}):await api('order/',{method:'POST',body:value});
        clearWarning();
        if(value===orderCache&&value!==null)emit('bayleaf:order-synced',result);
        return true;
      }catch(error){warnStorage();emit('bayleaf:order-error',{message:error.message});return false;}
    });
    return chain;
  }
  function saveOrder(value){
    orderCache=value;dirty=true;clearTimeout(timer);
    timer=setTimeout(()=>{dirty=false;sendOrder();},150);
    return true;
  }
  function flushOrder(){clearTimeout(timer);if(dirty){dirty=false;return sendOrder();}return chain;}
  function clearOrder(){clearTimeout(timer);dirty=false;orderCache=null;return sendOrder();}
  window.BayleafDemo={session,signIn,logout,home,go,api,bootMenu:()=>boot.menu,getOrder:()=>orderCache,saveOrder,flushOrder,clearOrder,storageAvailable:()=>!unavailable};
  // Let pages refresh server data (menu, transactions, reports) when the browser tab is used again.
  const dataChanged=()=>{if(document.visibilityState==='visible'&&boot.user)emit('bayleaf:data-changed');};
  window.addEventListener('focus',dataChanged);
  document.addEventListener('visibilitychange',dataChanged);
  const role=document.body.dataset.appRole;
  const current=session();
  if(role&&current?.role!==role){current?home(current.role,true):go('index.html',true);return;}
  if(document.body.hasAttribute('data-app-entry')&&current){home(current.role,true);return;}
  document.querySelectorAll('[data-demo-logout]').forEach(link=>link.addEventListener('click',event=>{event.preventDefault();logout();}));
  document.querySelectorAll('[data-pending]').forEach(control=>control.addEventListener('click',event=>{
    event.preventDefault();
    const message=document.querySelector('[data-pending-message]');
    if(message){message.hidden=false;message.textContent=control.dataset.pending+' is not implemented yet. No action or transaction has been performed.';message.focus({preventScroll:true});message.scrollIntoView({block:'nearest',behavior:'smooth'});}
  }));
})();
