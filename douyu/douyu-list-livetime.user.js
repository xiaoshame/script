// ==UserScript==
// @name         斗鱼列表页显示已开播时长
// @namespace    https://github.com/qianjiachun
// @version      1.0.0
// @description  在斗鱼首页、分类列表等直播间卡片左上角显示该直播间已开播多久
// @match        *://www.douyu.com/
// @match        *://www.douyu.com/?*
// @match        *://www.douyu.com/directory/*
// @match        *://www.douyu.com/g_*
// @grant        none
// @noframes
// @run-at       document-idle
// ==/UserScript==
(function () {
    "use strict";
    if (window.__exListLiveTime) return;
    window.__exListLiveTime = true;

    const API = "/swf_api/h5room/";
    const OK_TTL = 5 * 60 * 1000;
    const FAIL_TTL = 60 * 1000;
    const CONCURRENCY = 3;
    const BADGE_CLASS = "ex-live-time-badge";

    const cache = new Map();
    const pending = new Set();
    const queue = [];
    let running = 0;

    const style = document.createElement("style");
    style.textContent = `
        .${BADGE_CLASS}{position:absolute;left:6px;top:6px;z-index:6;padding:1px 6px;border-radius:3px;
            font:12px/18px "Microsoft YaHei",sans-serif;color:#fff;background:rgba(0,0,0,.65);
            pointer-events:none;white-space:nowrap}
        .${BADGE_CLASS}[data-level="1"]{background:rgba(230,126,34,.9)}
        .${BADGE_CLASS}[data-level="2"]{background:rgba(192,57,43,.9)}
        .${BADGE_CLASS}[hidden]{display:none}`;
    document.head.appendChild(style);

    const formatDuration = seconds => {
        const h = Math.floor(seconds / 3600);
        const m = Math.floor((seconds % 3600) / 60);
        if (h > 0) return h + "时" + String(m).padStart(2, "0") + "分";
        return m + "分";
    };

    const fetchRoom = async rid => {
        try {
            const response = await fetch(API + rid, { credentials: "include" });
            const result = await response.json();
            const start = Number(result.data.show_time);
            const live = Number(result.data.show_status) === 1 && Number.isFinite(start) && start > 0 && start !== 1428;
            cache.set(rid, { start, live, ok: true, at: Date.now() });
        } catch (error) {
            cache.set(rid, { ok: false, at: Date.now() });
        }
    };

    const pump = () => {
        while (running < CONCURRENCY && queue.length) {
            const rid = queue.shift();
            running++;
            fetchRoom(rid).finally(() => {
                running--;
                pending.delete(rid);
                render();
                setTimeout(pump, 100);
            });
        }
    };

    const isFresh = rid => {
        const entry = cache.get(rid);
        return !!entry && Date.now() - entry.at < (entry.ok ? OK_TTL : FAIL_TTL);
    };

    const request = rid => {
        if (isFresh(rid) || pending.has(rid)) return;
        pending.add(rid);
        queue.push(rid);
        pump();
    };

    // 卡片进入视口才请求，避免一次性请求整个列表
    const observer = new IntersectionObserver(entries => {
        for (const entry of entries) {
            if (entry.isIntersecting) request(entry.target.dataset.exRid);
        }
    }, { rootMargin: "300px" });

    const ridOf = anchor => {
        const match = (anchor.getAttribute("href") || "").match(/^(?:(?:https?:)?\/\/www\.douyu\.com)?\/(\d+)(?:[/?#]|$)/);
        return match ? match[1] : null;
    };

    const scan = () => {
        for (const anchor of document.querySelectorAll('a[class*="livingMask"]')) {
            const rid = ridOf(anchor);
            if (!rid) continue;
            const host = anchor.closest('[class*="cover"]') || anchor.parentElement;
            if (!host) continue;
            let badge = host.querySelector(":scope > ." + BADGE_CLASS);
            if (!badge) {
                if (getComputedStyle(host).position === "static") host.style.position = "relative";
                badge = document.createElement("span");
                badge.className = BADGE_CLASS;
                badge.hidden = true;
                host.appendChild(badge);
            }
            if (badge.dataset.exRid !== rid) {
                // 卡片被复用于另一个直播间时重置
                badge.dataset.exRid = rid;
                badge.hidden = true;
                host.dataset.exRid = rid;
                observer.unobserve(host);
                observer.observe(host);
            }
        }
        render();
    };

    const render = () => {
        const now = Math.floor(Date.now() / 1000);
        for (const badge of document.querySelectorAll("." + BADGE_CLASS)) {
            const entry = cache.get(badge.dataset.exRid);
            if (!entry || !entry.ok || !entry.live) {
                badge.hidden = true;
                continue;
            }
            const seconds = Math.max(0, now - entry.start);
            badge.textContent = "已播 " + formatDuration(seconds);
            badge.title = "开播时间:" + new Date(entry.start * 1000).toLocaleString();
            badge.dataset.level = seconds >= 8 * 3600 ? "2" : seconds >= 4 * 3600 ? "1" : "0";
            badge.hidden = false;
        }
    };

    let scanTimer = null;
    const scheduleScan = () => {
        clearTimeout(scanTimer);
        scanTimer = setTimeout(scan, 300);
    };

    new MutationObserver(scheduleScan).observe(document.body, { childList: true, subtree: true });
    setInterval(() => {
        render();
        // 长时间停留的页面：重新触发可见卡片的检查，刷新过期缓存
        for (const host of document.querySelectorAll("[data-ex-rid]:not(." + BADGE_CLASS + ")")) {
            observer.unobserve(host);
            observer.observe(host);
        }
    }, 30000);
    scan();
})();
