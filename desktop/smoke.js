// Test-only entry point, excluded from the production package.
const { app, dialog } = require("electron");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { setTimeout: wait } = require("node:timers/promises");
const out = fs.mkdtempSync(path.resolve(process.resourcesPath, "../../smoke-"));
app.setPath("userData", out);
const errors = [];
function finish(error) {
  fs.writeFileSync(path.join(out, "report.json"), JSON.stringify({
    ok: !error, error: error?.stack, errors
  }, null, 2));
  app.quit();
}
dialog.showErrorBox = (_, message) => finish(new Error(message));
let calls = 0;
dialog.showSaveDialog = async (_, options) => {
  if (++calls === 1) return { canceled: true };
  const ext = options.filters[0].extensions[0];
  assert.equal(path.extname(options.defaultPath), "." + ext);
  return { filePath: path.join(out, "导出 自定义名称." + ext), canceled: false };
};
app.once("browser-window-created", (_, win) => {
  win.show = () => {};
  const wc = win.webContents;
  wc.setBackgroundThrottling(false);
  wc.on("console-message", (_, level, message) => {
    if (level >= 2) errors.push(message);
  });
  wc.once("did-finish-load", () => run(wc).then(() => finish(), finish));
});
setTimeout(() => finish(new Error("Smoke test timed out")), 35000);
require("./main");

async function run(wc) {
  const js = code => wc.executeJavaScript(code);
  async function until(expression) {
    for (let i = 0; i < 80; ++i) {
      if (await js(expression)) return;
      await wait(100);
    }
    throw Error(expression + ": " + await js("document.body.innerText.slice(0,1600) + document.querySelector('#gen-hint').textContent"));
  }
  const click = id => js("document.getElementById('" + id + "').click()");
  const capture = async name => {
    await wait(250);
    const screenshot = await wc.capturePage();
    fs.writeFileSync(path.join(out, name + ".png"), screenshot.toPNG());
  };
  await until("!document.querySelector('#btn-generate').disabled");
  assert.equal(await js("typeof window.gsap"), "object");
  await wait(1800);
  await capture("workbench");
  await click("appearance-open");
  await js(`{
    const picker = document.querySelector('[name=accent]');
    picker.value = '#70afff';
    picker.dispatchEvent(new Event('input'));
    const font = document.getElementById('font-subtitle');
    font.value = 'KaiTi';
    font.dispatchEvent(new Event('change'));
    const input = font.parentElement.querySelector('[type=number]');
    input.value = 21;
    input.dispatchEvent(new Event('input'));
  }`);
  assert.equal(await js("getComputedStyle(document.querySelector('.flow-step strong')).fontSize"), "21px");
  await capture("appearance");
  await js("document.querySelector('#appearance-form').requestSubmit()");
  const loaded = new Promise(resolve => wc.once("did-finish-load", resolve));
  wc.reload();
  await loaded;
  await until("!document.querySelector('#btn-generate').disabled");
  assert.equal(await js("getComputedStyle(document.querySelector('.flow-step strong')).fontSize"), "21px");
  assert.equal(await js("getComputedStyle(document.querySelector('.hero-title .hl')).color"), "rgb(112, 175, 255)");
  await click("appearance-open");
  await click("appearance-reset");
  await click("appearance-cancel");
  await wait(100);
  assert.equal(await js("getComputedStyle(document.querySelector('.flow-step strong')).fontSize"), "21px");
  if (process.env.TLSIM_TEST_XML) {
    const source = process.env.TLSIM_TEST_XML;
    const encoded = fs.readFileSync(source).toString("base64");
    await js(`{
      const bytes = Uint8Array.from(atob('${encoded}'), ch => ch.charCodeAt(0));
      const transfer = new DataTransfer();
      transfer.items.add(new File([bytes], ${JSON.stringify(path.basename(source))}));
      document.querySelector('#dropzone').dispatchEvent(new DragEvent('drop', {dataTransfer: transfer}));
    }`);
    await until("document.querySelector('#drop-status').textContent.includes(' · XML · ')");
    assert.match(await js("document.querySelector('#check-list').textContent"), /XML/);
    await capture("xml-import");
  }
  for (const id of ["btn-generate", "btn-generate", "btn-coe"]) {
    await click(id);
    await until("!document.querySelector('#btn-generate').disabled");
    const hint = await js("document.querySelector('#gen-hint').textContent");
    assert.ok(hint.includes(calls === 1 ? "取消" : "导出 自定义名称"), hint);
  }
  assert.equal(calls, 3);
  const bin = fs.readFileSync(path.join(out, "导出 自定义名称.bin"));
  assert.equal(bin.subarray(0, 8).toString(), "TLSIMBIN");
  const coe = fs.readFileSync(path.join(out, "导出 自定义名称.coe"), "utf8");
  assert.match(coe, /memory_initialization_vector/i);
}
