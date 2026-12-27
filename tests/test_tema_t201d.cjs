// Contrato unitario del selector de tema (DOM y storage simulados).
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname,"../static/js/turnero_theme.js"),"utf8");
function iniciar({stored=null, systemDark=false, fails=false} = {}) {
  let click, ready, persisted=stored;
  const button = {textContent:"", attributes:{}, setAttribute(k,v){this.attributes[k]=v;},
                  addEventListener(k,fn){if(k==="click")click=fn;}};
  const document = {documentElement:{dataset:{}},getElementById(){return button;},
                    addEventListener(k,fn){if(k==="DOMContentLoaded")ready=fn;}};
  const localStorage = {
    getItem(){if(fails)throw Error("storage blocked");return persisted;},
    setItem(k,v){if(fails)throw Error("storage blocked");persisted=v;}
  };
  vm.runInNewContext(source,{document,localStorage,matchMedia:()=>({matches:systemDark})});
  ready();
  return {document,button,click:()=>click(),persisted:()=>persisted};
}
test("uses stored preference and toggles it",()=>{
  const t=iniciar({stored:"dark"});
  assert.equal(t.document.documentElement.dataset.theme,"dark");
  assert.equal(t.button.attributes["aria-pressed"],"true");
  t.click();
  assert.equal(t.document.documentElement.dataset.theme,"light");
  assert.equal(t.persisted(),"light");
  assert.equal(t.button.textContent,"Tema oscuro");
});
test("uses system preference when no valid stored value",()=>{
  const t=iniciar({stored:"invalid",systemDark:true});
  assert.equal(t.document.documentElement.dataset.theme,"dark");
});
test("keeps toggling if storage is unavailable",()=>{
  const t=iniciar({fails:true});
  assert.equal(t.document.documentElement.dataset.theme,"light");
  t.click();
  assert.equal(t.document.documentElement.dataset.theme,"dark");
});
