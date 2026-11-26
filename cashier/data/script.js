/* Cashier data adapter. Checkout, cash payment and receipts are handled by Django:
   GET /api/checkout/, POST /api/payment/, GET /api/transactions/ and /api/transactions/<id>/. */
(() => {
  'use strict';
  const demo=window.BayleafDemo;
  const dayKey=date=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Manila',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(date));
  async function getCheckout(){
    await demo.flushOrder(); // make sure Django has the latest order before reading the checkout
    return demo.api('checkout/');
  }
  async function completeCash(checkoutId,cash){
    return (await demo.api('payment/',{method:'POST',body:{checkoutId,cash}})).transaction;
  }
  async function listTransactions(){return (await demo.api('transactions/')).transactions;}
  async function getTransaction(id){
    try{return (await demo.api('transactions/'+encodeURIComponent(id)+'/')).transaction;}
    catch(error){if(error.status===404)return null;throw error;}
  }
  window.BayleafCashierData={getCheckout,completeCash,listTransactions,getTransaction,dayKey};
})();
