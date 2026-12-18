(() => {
  "use strict";
  const key = "tlsim.appearance.v1";
  const dialog = document.querySelector("#appearance");
  const style = document.documentElement.style;
  const colors = [
    ["accent", "主色", "#ff5b45"],
    ["green", "第一引导色", "#3fcf8e"],
    ["blue", "第二引导色", "#58a6ff"]
  ];
  const roles = [
    ["title", "主标题", 54, 24, 68],
    ["section", "章节标题", 26, 16, 40],
    ["subtitle", "小标题", 16, 12, 28],
    ["description", "描述", 16, 11, 24],
    ["note", "辅助说明", 13, 10, 22]
  ];
  const fonts = {
    "默认字体": "", "微软雅黑": "Microsoft YaHei", "等线": "DengXian",
    "宋体": "SimSun", "黑体": "SimHei", "楷体": "KaiTi", "仿宋": "FangSong",
    "Segoe UI": "Segoe UI", "Arial": "Arial", "Consolas": "Consolas"
  };

  function add(parent, tag, attributes = {}) {
    const child = Object.assign(document.createElement(tag), attributes);
    parent.append(child);
    return child;
  }

  const controls = [];
  for (const [id, label, initial] of colors) {
    const box = add(document.querySelector("#appearance-colors"), "label", { textContent: label });
    const picker = add(box, "input", { type: "color", name: id });
    const value = add(box, "span");
    const control = {
      load(data) {
        picker.value = /^#[a-f0-9]{6}$/i.test(data[id]) ? data[id] : initial;
        this.preview();
      },
      preview() {
        const hex = picker.value;
        const rgb = hex.slice(1).match(/../g).map(pair => parseInt(pair, 16));
        value.textContent = hex.toUpperCase();
        style.setProperty("--" + id, hex);
        style.setProperty("--" + id + "-rgb", rgb.join(","));
        if (id === "accent") {
          const [r, g, b] = rgb.map(n => n / 255).map(x =>
            x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4);
          const dark = 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.19;
          style.setProperty("--accent-ink", dark ? "#fff" : "#100b0a");
        }
      },
      save(data) { data[id] = picker.value; }
    };
    controls.push(control);
    picker.oninput = () => control.preview();
  }

  for (const [id, label, initial, min, max] of roles) {
    const row = add(document.querySelector("#appearance-fonts"), "div", { className: "font-row" });
    add(row, "label", { htmlFor: "font-" + id, textContent: label });
    const select = add(row, "select", { id: "font-" + id });
    for (const [name, face] of Object.entries(fonts)) select.add(new Option(name, face));
    const slider = add(row, "input", { type: "range", min, max, ariaLabel: label + "字号" });
    const number = add(row, "input", {
      type: "number", required: true, min, max, ariaLabel: label + "字号（像素）"
    });
    add(row, "span", { textContent: "px" });
    const family = "--" + id + "-font";
    const size = "--" + id + "-size";
    function preview() {
      style.setProperty(family, select.value ? '"' + select.value + '", var(--sans)' : "");
      style.setProperty(size, slider.value + "px");
    }
    select.onchange = preview;
    slider.oninput = () => {
      number.value = slider.value;
      preview();
    };
    number.oninput = () => {
      if (!number.validity.valid) return;
      slider.value = number.value;
      preview();
    };
    controls.push({
      load(data) {
        const entry = data[id] || {};
        select.value = Object.values(fonts).includes(entry.font) ? entry.font : "";
        const valid = Number.isInteger(entry.size) && entry.size >= min && entry.size <= max;
        slider.value = number.value = valid ? entry.size : initial;
        preview();
      },
      save(data) {
        data[id] = { font: select.value, size: number.valueAsNumber };
      }
    });
  }

  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(key)) || {}; } catch { /* 使用默认外观 */ }
  const load = data => controls.forEach(c => c.load(data));
  load(saved);
  document.querySelector("#appearance-open").onclick = () => dialog.showModal();
  document.querySelector("#appearance-reset").onclick = () => load({});
  function discard() {
    load(saved);
    dialog.close();
  }
  document.querySelector("#appearance-close").onclick = discard;
  document.querySelector("#appearance-cancel").onclick = discard;
  dialog.oncancel = discard;
  dialog.onclose = () => window.ScrollTrigger?.refresh();
  document.querySelector("#appearance-form").onsubmit = event => {
    event.preventDefault();
    const data = {};
    controls.forEach(c => c.save(data));
    try {
      localStorage.setItem(key, JSON.stringify(data));
      saved = data;
      dialog.close();
    } catch {
      document.querySelector("#appearance-message").textContent = "保存失败，请检查本地存储权限。";
    }
  };
})();
