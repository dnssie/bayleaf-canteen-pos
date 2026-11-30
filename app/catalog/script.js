/* Menu adapter. The menu lives in Django (GET /api/menu/, POST /api/admin/menu/...); this keeps a local copy
   so the existing ordering code can read it synchronously, and refreshes it from the server. */
(() => {
  'use strict';
  const demo=window.BayleafDemo,key='bayleaf.server.menu',categories=['Ulam','Gulay','Rice','Add-ons'];
  const copy=value=>JSON.parse(JSON.stringify(value));
  const catalog=[];let error=null;
  const unavailable=()=>new Error('The menu is unavailable. Please try again or contact the administrator.');
  function replace(items){const changed=JSON.stringify(items)!==JSON.stringify(catalog);catalog.splice(0,catalog.length,...copy(items));error=null;return changed;}
  // `initial` (the old built-in sample menu) is ignored: Django's menu, delivered with the page, is the only source.
  function load(initial){
    const items=demo.bootMenu();
    if(Array.isArray(items))replace(items);else{catalog.splice(0,catalog.length);error=unavailable();}
    return catalog;
  }
  function refresh(){if(error)throw error;return catalog;}
  async function fetchMenu(){
    try{return (await demo.api('menu/')).items;}
    catch(e){if(e.status===0||e.status>=500){error=unavailable();}throw e;}
  }
  async function listMenu(){const items=await fetchMenu();replace(items);return copy(catalog);}
  async function mutate(path,body){
    const data=await demo.api(path,{method:'POST',body});
    const saved=data.item;
    const index=catalog.findIndex(item=>item.id===saved.id);
    if(index<0)catalog.push(saved);else catalog[index]=saved;
    error=null;
    window.dispatchEvent(new CustomEvent('bayleaf:catalog-changed'));
    return data.item;
  }
  const signature=m=>JSON.stringify(m);
  async function saveItem(id,values,expected){
    const body={name:values.name,category:values.category,price:values.price};
    if(!id)return mutate('admin/menu/',body);
    return mutate('admin/menu/'+encodeURIComponent(id)+'/',{...body,expected});
  }
  async function setAvailability(id,active,expected){
    return mutate('admin/menu/'+encodeURIComponent(id)+'/availability/',{active:!!active,expected});
  }
  // Pick up menu changes made elsewhere (e.g. Admin edits while the Cashier page stays open).
  window.addEventListener('bayleaf:data-changed',async()=>{
    try{const items=await fetchMenu();if(replace(items))window.dispatchEvent(new CustomEvent('bayleaf:catalog-changed'));}catch{}
  });
  window.BayleafCatalogData={load,refresh,listMenu,saveItem,setAvailability,signature,categories,getError:()=>error,key};
})();
