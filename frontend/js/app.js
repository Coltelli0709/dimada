/* ==========================================================================
   TL仿真工坊 · TLSim Workbench — 前端交互 + GSAP 动效
   依赖（可选，CDN 失败时动画降级，功能不受影响）：
     gsap 3.12.x / ScrollTrigger / Flip
   ========================================================================== */
(function () {
  "use strict";

  var state = { name: null, bytes: null, summary: null, view: "byte", busy: false, board: "cap75t" };

  var hasGsap = typeof window.gsap !== "undefined";
  var hasScrollTrigger = hasGsap && typeof window.ScrollTrigger !== "undefined";
  var hasFlip = hasGsap && typeof window.Flip !== "undefined";
  var REDUCED = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var D = REDUCED ? 0.001 : 1; /* 动画时长系数 */

  /* ------------------------------------------------------------------ 基础工具 */

  function $(sel, root) { return (root || document).querySelector(sel); }

  function $all(sel, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(sel));
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function api(path, opts) {
    return fetch(path, opts || {}).catch(function () {
      throw new Error("无法连接后端（Failed to fetch）：请运行 python app.py serve 并通过 http://127.0.0.1:8760/ 打开本页，不要直接双击 index.html");
    }).then(function (resp) {
      return resp.json().catch(function () {
        return { ok: false, error: "后端返回了非 JSON 响应（HTTP " + resp.status + "）" };
      });
    }).then(function (data) {
      if (!data || data.ok === false) throw new Error((data && data.error) || "请求失败");
      return data;
    });
  }

  function b64ToBytes(b64) {
    var raw = window.atob(b64);
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  function downloadBytes(bytes, filename, mime) {
    var blob = new Blob([bytes], { type: mime || "application/octet-stream" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(function () {
      URL.revokeObjectURL(url);
      if (a.parentNode) a.parentNode.removeChild(a);
    }, 1500);
  }

  /* ------------------------------------------------------------------ GSAP 初始化 */

  function initGsap() {
    if (!hasGsap) return;
    if (hasScrollTrigger) gsap.registerPlugin(ScrollTrigger);
    if (hasFlip) gsap.registerPlugin(Flip);
    gsap.defaults({ duration: 0.5 * D, ease: "power2.out" });
  }

  function initIntro() {
    if (!hasGsap) return;
    var tl = gsap.timeline({ defaults: { ease: "power3.out" } });
    tl.addLabel("nav", 0)
      .from(".topbar", { y: -36, autoAlpha: 0, duration: 0.5 * D }, "nav")
      .from(".hero .eyebrow", { y: 18, autoAlpha: 0, duration: 0.5 * D }, "nav+=0.12")
      .from("#hero-title .w, #hero-title .hl, #hero-title .hl2",
        { yPercent: 110, autoAlpha: 0, stagger: 0.07 * D, duration: 0.7 * D }, "nav+=0.2")
      .from(".hero .sub", { y: 18, autoAlpha: 0, duration: 0.6 * D }, "nav+=0.45")
      .from(".hero .stat", { y: 16, autoAlpha: 0, stagger: 0.08 * D, duration: 0.5 * D }, "nav+=0.55")
      .from("#drop-card",
        { scale: 0.92, rotationX: 10, transformPerspective: 900, autoAlpha: 0,
          duration: 0.75 * D, ease: "back.out(1.4)" }, "nav+=0.35")
      .from(".flow-step", { y: 26, autoAlpha: 0, stagger: 0.08 * D, duration: 0.5 * D }, "nav+=0.7");
  }

  function initScrollFx() {
    if (!hasScrollTrigger || REDUCED) return;

    gsap.set(".reveal", { autoAlpha: 0, y: 26 });
    ScrollTrigger.batch(".reveal", {
      start: "top 88%",
      once: true,
      onEnter: function (els) {
        gsap.to(els, { autoAlpha: 1, y: 0, stagger: 0.09, duration: 0.6, overwrite: true });
      }
    });

    /* 顶部阅读进度条：整页滚动进度 → scaleX */
    gsap.to(".scroll-progress", {
      scaleX: 1,
      ease: "none",
      scrollTrigger: {
        trigger: document.body,
        start: "top top",
        end: "bottom bottom",
        scrub: 0.3
      }
    });

    /* 背景光晕视差 */
    gsap.to(".hero-glow", {
      yPercent: 26,
      ease: "none",
      scrollTrigger: {
        trigger: "#hero",
        start: "top top",
        end: "bottom top",
        scrub: true
      }
    });

    if (typeof ScrollTrigger.refresh === "function") ScrollTrigger.refresh();
  }

  /* ------------------------------------------------------------------ 连接状态 / 提示 */

  function setConn(ok, text) {
    var dot = $("#conn-dot"), tx = $("#conn-text");
    if (dot) dot.className = "conn-dot " + (ok ? "ok" : "bad");
    if (tx) tx.textContent = text;
  }

  function setStatus(msg, isError) {
    var n = $("#drop-status");
    if (!n) return;
    n.textContent = msg;
    n.classList.toggle("is-error", !!isError);
    if (hasGsap) {
      gsap.fromTo(n, { autoAlpha: 0.4 }, { autoAlpha: 1, duration: 0.25 * D, overwrite: true });
    }
  }

  var toastTimer = null;

  function toast(msg) {
    var t = $("#toast"), inner = $("#toast-inner");
    if (!t || !inner) return;
    inner.textContent = msg;
    clearTimeout(toastTimer);
    if (hasGsap) {
      gsap.killTweensOf(t);
      gsap.fromTo(t, { autoAlpha: 0, y: 14 }, { autoAlpha: 1, y: 0, duration: 0.3 * D, overwrite: true });
      toastTimer = setTimeout(function () {
        gsap.to(t, { autoAlpha: 0, y: 10, duration: 0.35 * D });
      }, 2600);
    } else {
      t.style.visibility = "visible";
      t.style.opacity = "1";
      toastTimer = setTimeout(function () {
        t.style.opacity = "0";
      }, 2600);
    }
  }

  /* ------------------------------------------------------------------ 数据加载 */

  function readFile(file) {
    if (!file) return;
    if (!/\.(tlscan|xml)$/i.test(file.name)) {
      toast("提示：通常应是 .tlscan 文件，仍在尝试解析 " + file.name);
    }
    var reader = new FileReader();
    reader.onload = function () {
      inspectBytes(new Uint8Array(reader.result), file.name, false);
    };
    reader.onerror = function () {
      setStatus("读取文件失败：" + file.name, true);
    };
    reader.readAsArrayBuffer(file);
  }

  function loadSample(key, silent) {
    setStatus("正在读取内置样本 " + key + " …");
    return fetch("/api/sample/" + encodeURIComponent(key)).then(function (r) {
      if (!r.ok) throw new Error("获取内置样本失败（HTTP " + r.status + "）");
      var fn = r.headers.get("X-Tlsim-Filename");
      var name = fn ? decodeURIComponent(fn) : (key + ".tlscan");
      return r.arrayBuffer().then(function (buf) {
        return { name: name, bytes: new Uint8Array(buf) };
      });
    }).then(function (item) {
      return inspectBytes(item.bytes, item.name, silent);
    }).catch(function (err) {
      var msg = (err && err.message === "Failed to fetch")
        ? "无法连接后端（Failed to fetch）：请确认 python app.py serve 仍在运行，且页面来自 http://127.0.0.1:8760/"
        : err.message;
      setStatus("样本读取失败：" + msg, true);
    });
  }

  function inspectBytes(bytes, name, silent) {
    if (!bytes || bytes.length === 0) {
      setStatus("文件为空", true);
      return Promise.resolve();
    }
    if (bytes.length > 8 * 1024 * 1024) {
      setStatus("文件超过 8 MB 上限", true);
      return Promise.resolve();
    }
    state.bytes = bytes;
    state.summary = null;
    $("#btn-generate").disabled = true;
    $("#btn-coe").disabled = true;
    $("#gen-result").textContent = "";
    $("#gen-hint").textContent = "正在解析 " + name;
    state.name = name;
    setStatus("正在解析 " + name + " …");
    return api("/api/inspect?name=" + encodeURIComponent(name) + "&board=" + encodeURIComponent(state.board || "cap75t"), {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: bytes
    }).then(function (summary) {
      if (state.bytes !== bytes) return;
      render(summary);
      if (!silent) toast("解析完成：" + summary.device.sysid + " · " + summary.device.class_text);
    }).catch(function (err) {
      if (state.bytes !== bytes) return;
      state.summary = null;
      $("#gen-hint").textContent = "解析失败，请重新选择文件";
      setStatus("解析失败：" + err.message, true);
      toast("解析失败：" + err.message);
    });
  }

  /* ------------------------------------------------------------------ 渲染 */

  function render(s) {
    state.summary = s;
    $("#ws-file").textContent = s.source.name + " · " + s.tlscan.format + " · " + s.source.size + " 字节 · CRC32 " + s.source.crc32;

    renderDevice(s);
    renderBars(s);
    renderCaps(s);
    renderCfgGrid(s);
    renderMaskGrid(s);
    renderChecks(s);
    renderSections(s.image_preview);
    renderStats(s);

    setLoaded(true);
    $("#btn-generate").disabled = false;
    $("#btn-coe").disabled = false;
    $("#view-toggle").disabled = false;
    $("#gen-hint").textContent = "已就绪：" + s.device.sysid + (s.board ? " · " + s.board.name : "") + " · 预览镜像 " + s.image_preview.size + " 字节";
    $("#gen-result").textContent = "";

    markFlow(4);
    setStatus("已解析 " + s.source.name + " · " + s.tlscan.format + " · " + s.device.sysid + " · " + s.device.class_text +
      " · 预览镜像 " + s.image_preview.size + " 字节", false);

    if (hasGsap) {
      /* 卡片容器本身由 ScrollTrigger 做滚动显现，这里只动卡片内部的值 */
      gsap.from("#id-grid .id-value",
        { y: 12, autoAlpha: 0, stagger: 0.04 * D, duration: 0.35 * D, overwrite: true });
      gsap.from("#bar-list .bar-row, #cap-list .cap-item",
        { x: -12, autoAlpha: 0, stagger: 0.04 * D, duration: 0.35 * D, overwrite: true });
      gsap.from("#cfg-grid .cfg-row",
        { autoAlpha: 0, y: 8, stagger: 0.015 * D, duration: 0.3 * D, ease: "power1.out", overwrite: true });
      gsap.from("#mask-grid .mask-cell",
        { autoAlpha: 0, scale: 0.6, stagger: 0.008 * D, duration: 0.3 * D, ease: "back.out(2)", overwrite: true });
      gsap.from("#section-list .sec-row",
        { x: 14, autoAlpha: 0, stagger: 0.05 * D, duration: 0.35 * D, overwrite: true });
      gsap.from("#check-list .check",
        { y: 10, autoAlpha: 0, stagger: 0.04 * D, duration: 0.3 * D, overwrite: true });
    }

    if (hasScrollTrigger && typeof ScrollTrigger.refresh === "function") ScrollTrigger.refresh();
  }

  function setLoaded(loaded) {
    var card = $("#drop-card");
    if (!card) return;
    if (hasFlip) {
      var st = Flip.getState(card);
      card.classList.toggle("is-loaded", loaded);
      Flip.from(st, { duration: 0.5 * D, ease: "power2.inOut", scale: true });
    } else {
      card.classList.toggle("is-loaded", loaded);
    }
  }

  function renderDevice(s) {
    var dev = s.device;
    $("#id-vendor").textContent = dev.vendor_id;
    $("#id-vendor-name").textContent = dev.vendor_name || "未知厂商";
    $("#id-device").textContent = dev.device_id;
    $("#id-device-note").textContent = "子系统 " + dev.subsystem;
    $("#id-class").textContent = dev.class_text;
    $("#id-class-note").textContent = "类 " + dev.class_code + " · 子类 " + dev.subclass + " · 接口 " + dev.prog_if;
    $("#id-rev").textContent = dev.revision_id;
    $("#id-rev-note").textContent = dev.header_type_text;
    $("#id-int").textContent = dev.interrupt_pin;
    $("#id-int-note").textContent = "中断线 " + dev.interrupt_line + " · 状态 " + dev.status;
    $("#id-cmd").textContent = dev.command;

    var flags = $("#cmd-flags");
    flags.textContent = "";
    (dev.command_bits || []).forEach(function (b) {
      var chip = el("span", "cmd-bit" + (b.on ? " on" : ""), b.name);
      chip.title = "Command bit " + b.bit + (b.on ? "（已置位）" : "（未置位）");
      flags.appendChild(chip);
    });
  }

  function renderBars(s) {
    var box = $("#bar-list");
    box.textContent = "";
    $("#bar-count").textContent = s.bars.length + " 个";
    if (!s.bars.length) {
      box.appendChild(el("p", "empty", "该设备没有已使用的 BAR，或缺少 BAR 容量探测条目。"));
      return;
    }
    s.bars.forEach(function (b) {
      var row = el("div", "bar-row");
      row.appendChild(el("span", "bar-tag", "BAR" + b.index));
      row.appendChild(el("span", "bar-kind", b.kind_name + (b.prefetchable ? " · 可预取" : "")));
      row.appendChild(el("span", "bar-base", b.base));
      row.appendChild(el("span", "bar-size", b.size_text));
      row.title = "BAR" + b.index + "：基址 " + b.base + "，容量 " + b.size_text;
      box.appendChild(row);
    });
  }

  function hexOf(v, width) {
    if (v === undefined || v === null) return "?";
    if (typeof v === "string") return v;
    var h = Number(v).toString(16);
    while (h.length < (width || 8)) h = "0" + h;
    return "0x" + h;
  }

  function capDetailText(c) {
    var d = c.details || {};
    var id = c.id_num;
    if (id === 0x01) {
      return "PMCSR " + hexOf(d.pmcsr, 4) + " · PMC " + hexOf(d.pmc, 4);
    }
    if (id === 0x05) {
      return (d.is_64bit ? "64 位" : "32 位") +
        " · 地址 " + hexOf(d.addr, 8) +
        " · 数据 " + hexOf(d.data, 4) +
        (d.enable ? " · 已使能" : " · 未使能") +
        (d.per_vector_masking ? " · 每向量屏蔽" : "");
    }
    if (id === 0x11) {
      return d.table_size + " 个向量 · 表 BIR" + d.table_bir + " @ " + hexOf(d.table_offset, 4) +
        " · PBA BIR" + d.pba_bir + " @ " + hexOf(d.pba_offset, 4) +
        (d.enable ? " · 已使能" : " · 未使能");
    }
    if (id === 0x10) {
      return "能力版本 " + d.version +
        " · 最大链路 " + d.link_speed_gt + " GT/s ×" + d.max_link_width +
        " · 当前 " + d.cur_link_speed_gt + " GT/s ×" + d.cur_link_width +
        " · 最大负载 " + d.max_payload_bytes + " B";
    }
    return "首 DWORD " + (d.first_dword || "?");
  }

  function renderCaps(s) {
    var list = $("#cap-list");
    list.textContent = "";
    $("#cap-count").textContent = s.capabilities.length + " 个节点";
    if (!s.capabilities.length) {
      list.appendChild(el("li", "empty", "配置空间中未发现能力链表（Capabilities Pointer 为 0）。"));
      return;
    }
    s.capabilities.forEach(function (c) {
      var li = el("li", "cap-item");
      li.appendChild(el("span", "cap-id", c.id));
      var main = el("div", "cap-main");
      main.appendChild(el("strong", "cap-name", c.name));
      main.appendChild(el("div", "cap-detail", capDetailText(c)));
      li.appendChild(main);
      li.appendChild(el("span", "cap-off", "@ " + c.offset));
      list.appendChild(li);
    });
  }

  var CAP_PALETTE = ["b-cap0", "b-cap1", "b-cap2", "b-cap3", "b-cap4", "b-cap5"];

  function sortedCaps(s) {
    return (s.capabilities || []).slice().sort(function (a, b) {
      return parseInt(a.offset, 16) - parseInt(b.offset, 16);
    });
  }

  function regionMap(s) {
    var map = new Array(256);
    for (var i = 0; i < 256; i++) map[i] = "b-rsv";
    function mark(from, to, cls) {
      for (var k = from; k < to && k < 256; k++) map[k] = cls;
    }
    mark(0x00, 0x04, "b-vid");
    mark(0x04, 0x08, "b-cmd");
    mark(0x08, 0x10, "b-cls");
    mark(0x10, 0x28, "b-bar");
    mark(0x2C, 0x30, "b-ss");
    mark(0x30, 0x34, "b-bar");
    mark(0x34, 0x38, "b-cap");
    mark(0x3C, 0x40, "b-int");
    var caps = sortedCaps(s);
    for (var c = 0; c < caps.length; c++) {
      var start = parseInt(caps[c].offset, 16);
      var end = (c + 1 < caps.length) ? parseInt(caps[c + 1].offset, 16) : 0x100;
      if (end <= start) end = Math.min(start + 4, 0x100);
      for (var b = start; b < end && b < 256; b++) map[b] = CAP_PALETTE[c % CAP_PALETTE.length];
    }
    return map;
  }

  function renderLegend(s) {
    var box = $("#cfg-legend");
    box.textContent = "";
    sortedCaps(s).forEach(function (c, i) {
      var it = el("span", "legend-item");
      it.appendChild(el("i", "legend-dot " + CAP_PALETTE[i % CAP_PALETTE.length]));
      it.appendChild(document.createTextNode(c.name + " @" + c.offset));
      box.appendChild(it);
    });
  }

  function renderCfgGrid(s) {
    var grid = $("#cfg-grid");
    grid.textContent = "";
    var map = regionMap(s);
    var hex = s.config_space.hex;
    var view = state.view;
    var row, col, off, cell, r;

    if (view === "byte") {
      for (row = 0; row < 16; row++) {
        r = el("div", "cfg-row");
        r.appendChild(el("span", "cfg-addr", "0x" + (row * 16).toString(16).padStart(2, "0")));
        for (col = 0; col < 16; col++) {
          off = row * 16 + col;
          var byteHex = hex.substr(off * 2, 2);
          cell = el("span", "cfg-byte " + map[off], byteHex);
          cell.title = "偏移 0x" + off.toString(16).padStart(3, "0") +
            " · 值 0x" + byteHex + " (" + parseInt(byteHex, 16) + ")";
          r.appendChild(cell);
        }
        grid.appendChild(r);
      }
    } else {
      for (row = 0; row < 16; row++) {
        r = el("div", "cfg-row dword-row");
        r.appendChild(el("span", "cfg-addr", "0x" + (row * 16).toString(16).padStart(2, "0")));
        for (col = 0; col < 4; col++) {
          var idx = row * 4 + col;
          var dw = s.config_space.dwords[idx] || "0x00000000";
          cell = el("span", "cfg-dw " + map[idx * 4], dw.slice(2));
          cell.title = "DWORD " + idx + " · 偏移 0x" + (idx * 4).toString(16).padStart(2, "0") + " · " + dw;
          r.appendChild(cell);
        }
        grid.appendChild(r);
      }
    }
    renderLegend(s);
  }

  function renderMaskGrid(s) {
    var grid = $("#mask-grid");
    grid.textContent = "";
    var count = 0;
    s.writemask.forEach(function (m, i) {
      var on = m !== "0x00000000";
      if (on) count++;
      var cell = el("span", "mask-cell" + (on ? " on" : ""), m.slice(2));
      cell.title = "DWORD " + i + " · 偏移 0x" + (i * 4).toString(16).padStart(2, "0") + " → " + m;
      grid.appendChild(cell);
    });
    $("#mask-count").textContent = count + " 个可写 DWORD";
  }

  function renderChecks(s) {
    var ul = $("#check-list");
    ul.textContent = "";
    s.checks.forEach(function (c) {
      var li = el("li", "check");
      li.appendChild(el("span", "check-mark", "OK"));
      var body = el("div", "check-body");
      body.appendChild(el("strong", "check-name", c.name));
      body.appendChild(el("span", "check-detail", c.detail));
      li.appendChild(body);
      ul.appendChild(li);
    });
  }

  function renderSections(preview) {
    var ol = $("#section-list");
    ol.textContent = "";
    $("#preview-size").textContent = preview.size + " 字节 · " + preview.crc32;
    preview.sections.forEach(function (sec) {
      var li = el("li", "sec-row");
      li.appendChild(el("span", "sec-tag", sec.tag));
      li.appendChild(el("span", "sec-meta", sec.size + " 字节 · offset 0x" + sec.offset.toString(16)));
      li.appendChild(el("span", "sec-crc", sec.crc32));
      ol.appendChild(li);
    });
  }

  function animateNumber(node, to) {
    if (!node) return;
    if (!hasGsap || REDUCED) {
      node.textContent = to.toLocaleString("zh-CN");
      return;
    }
    var obj = { v: Number(String(node.textContent).replace(/[^\d]/g, "")) || 0 };
    if (node._tween) node._tween.kill();
    node._tween = gsap.to(obj, {
      v: to,
      duration: 0.9 * D,
      ease: "power2.out",
      overwrite: true,
      onUpdate: function () { node.textContent = Math.round(obj.v).toLocaleString("zh-CN"); }
    });
  }

  function renderStats(s) {
    var prev = s.image_preview || {};
    animateNumber($("#stat-caps"), s.capabilities.length);
    animateNumber($("#stat-mask"), s.writemask.filter(function (x) { return x !== "0x00000000"; }).length);
    animateNumber($("#stat-size"), prev.size || 0);
    var sd = $("#stat-device");
    sd.textContent = s.device.sysid;
    if (hasGsap) {
      gsap.fromTo(sd, { scale: 0.85, autoAlpha: 0.4 },
        { scale: 1, autoAlpha: 1, duration: 0.4 * D, ease: "back.out(2)", overwrite: true });
    }
  }

  function markFlow(count) {
    var steps = $all(".flow-step");
    steps.forEach(function (li, i) {
      li.classList.toggle("done", i < count);
      li.classList.toggle("current", i === count);
    });
    if (hasGsap && count > 0 && !REDUCED) {
      gsap.fromTo(steps.slice(0, count), { scale: 0.96 },
        { scale: 1, duration: 0.35 * D, stagger: 0.06 * D, ease: "back.out(2)",
          overwrite: true, clearProps: "scale" });
    }
  }

  /* ------------------------------------------------------------------ 交互 */

  function onToggleView() {
    if (!state.summary) return;
    state.view = state.view === "byte" ? "dword" : "byte";
    renderCfgGrid(state.summary);
    if (hasGsap) {
      gsap.from("#cfg-grid .cfg-row",
        { autoAlpha: 0, y: 8, duration: 0.28 * D, stagger: 0.012 * D, ease: "power1.out", overwrite: true });
    }
  }

  function generate(fmt) {
    if (!state.bytes || !state.summary || state.busy) return;
    state.busy = true;
    var btn = $("#btn-generate"), btnCoe = $("#btn-coe");
    btn.disabled = true;
    btnCoe.disabled = true;
    $("#gen-hint").textContent = "正在" + (fmt === "simbin" ? "生成仿真 .bin" : "导出 .coe") + " …";

    api("/api/convert?format=" + encodeURIComponent(fmt) + "&name=" + encodeURIComponent(state.name || "upload.tlscan") + "&board=" + encodeURIComponent(state.board || "cap75t"), {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: state.bytes
    }).then(async function (res) {
      var bin = b64ToBytes(res.b64);
      if (window.tlsimDesktop) {
        $("#gen-hint").textContent = "请选择保存位置和文件名…";
        var saved = await window.tlsimDesktop.save(res.filename, bin);
        if (!saved) {
          $("#gen-hint").textContent = "已取消保存，可重新导出。";
          return;
        }
        res.filename = saved.name;
        res.savedPath = saved.path;
      } else {
        downloadBytes(bin, res.filename, res.mime);
      }
      if (fmt === "simbin") {
        markFlow(5);
        playGenerateFx();
        renderResult(res);
      } else {
        toast("已导出 " + res.filename + "（" + res.size + " 字节）");
      }
      $("#gen-hint").textContent = (res.savedPath ? "已保存至 " + res.savedPath : "已生成 " + res.filename) + " · " + res.size + " 字节";
    }).catch(function (err) {
      $("#gen-hint").textContent = "生成失败：" + err.message;
      toast("生成失败：" + err.message);
    }).then(function () {
      state.busy = false;
      btn.disabled = false;
      btnCoe.disabled = false;
    });
  }

  function playGenerateFx() {
    if (!hasGsap) return;
    gsap.fromTo("#gen-bar", { scaleX: 0 },
      { scaleX: 1, duration: 0.9 * D, ease: "power2.inOut", overwrite: true });
    gsap.fromTo("#gen-result", { autoAlpha: 0, y: 10 },
      { autoAlpha: 1, y: 0, duration: 0.4 * D, delay: 0.25 * D, overwrite: true });
    gsap.from("#section-list .sec-row",
      { x: 16, autoAlpha: 0, stagger: 0.06 * D, duration: 0.35 * D, delay: 0.2 * D,
        ease: "power2.out", overwrite: true });
  }

  function renderResult(res) {
    var box = $("#gen-result");
    box.textContent = "";
    box.appendChild(el("div", "result-file", res.filename));
    var dl = el("dl", "result-grid");
    var items = [
      ["大小", res.size + " 字节"],
      ["CRC32", res.crc32],
      ["SHA-256", res.sha256.slice(0, 16) + "…"],
      ["格式", "TLSIMBIN v1"]
    ];
    if (res.board) items.push(["开发板", res.board.name + " · " + res.board.code]);
    items.forEach(function (kv) {
      var w = el("div", "result-kv");
      w.appendChild(el("dt", null, kv[0]));
      w.appendChild(el("dd", null, kv[1]));
      dl.appendChild(w);
    });
    box.appendChild(dl);
    box.appendChild(el("p", "result-note",
      res.savedPath ? "已保存至 " + res.savedPath :
        "浏览器已开始下载。可在项目目录执行 python app.py verify " + res.filename + " 复核镜像。"));
    box.title = "SHA-256: " + res.sha256;
  }

  /* ------------------------------------------------------------------ 事件绑定与启动 */

  function bindEvents() {
    var input = $("#file-input"), zone = $("#dropzone");
    if (zone && input) {
      zone.setAttribute("tabindex", "0");
      zone.setAttribute("role", "button");
      zone.setAttribute("aria-label", "选择或拖入 .tlscan 文件");
      zone.addEventListener("click", function () { input.click(); });
      zone.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          input.click();
        }
      });
      input.addEventListener("change", function () {
        if (input.files && input.files[0]) readFile(input.files[0]);
        input.value = "";
      });
      ["dragenter", "dragover"].forEach(function (ev) {
        zone.addEventListener(ev, function (e) {
          e.preventDefault();
          e.stopPropagation();
          zone.classList.add("is-over");
        });
      });
      ["dragleave", "drop"].forEach(function (ev) {
        zone.addEventListener(ev, function (e) {
          e.preventDefault();
          e.stopPropagation();
          zone.classList.remove("is-over");
        });
      });
      zone.addEventListener("drop", function (e) {
        var files = e.dataTransfer && e.dataTransfer.files;
        if (files && files.length) readFile(files[0]);
      });
    }

    /* 阻止把文件拖出放置区时浏览器直接打开它 */
    ["dragover", "drop"].forEach(function (ev) {
      window.addEventListener(ev, function (e) { e.preventDefault(); });
    });

    $all(".chip-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (btn.getAttribute("data-sample")) loadSample(btn.getAttribute("data-sample"), false);
      });
    });

    var tg = $("#view-toggle");
    if (tg) tg.addEventListener("click", onToggleView);

    var boardSel = $("#board-select");
    if (boardSel) {
      state.board = boardSel.value || "cap75t";
      boardSel.addEventListener("change", function () {
        state.board = boardSel.value || "cap75t";
        if (state.bytes && state.name) inspectBytes(state.bytes, state.name, true);
      });
    }
    var bg = $("#btn-generate");
    if (bg) bg.addEventListener("click", function () { generate("simbin"); });
    var bc = $("#btn-coe");
    if (bc) bc.addEventListener("click", function () { generate("coe"); });
  }

  function boot() {
    if (window.tlsimDesktop) $("#export-note").textContent = "导出时可选择保存位置并修改文件名。";
    initGsap();
    initIntro();
    initScrollFx();
    bindEvents();

    /* 以 file:// 直接打开时相对路径的 /api/* 无法到达任何后端，提前给出明确提示 */
    if (window.location.protocol === "file:") {
      setConn(false, "当前以 file:// 直接打开，无法调用后端");
      setStatus("请先运行 python app.py serve，再在浏览器打开 http://127.0.0.1:8760/（不要直接双击 index.html）", true);
      return;
    }

    api("/api/health").then(function (h) {
      setConn(true, "后端已连接 · tlsim v" + h.version);
      var fv = $("#foot-ver");
      if (fv) fv.textContent = "v" + h.version;
      loadSample("realtek-rtl8125", true);
    }).catch(function () {
      setConn(false, "后端未连接：请在项目目录运行 python app.py serve");
      setStatus("后端未连接。请先运行 python app.py serve，再打开 http://127.0.0.1:8760/", true);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
