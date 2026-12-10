/* Виртуальный помощник (common_models.assistant). Разметка — widget.html,
   снаружи доступно window.ChatModule: open(), close(), toggleChat();
   элементы страницы с атрибутом data-cma-trigger открывают чат по клику.

   Экраны: chats (список обращений, до max_chats), topics (тема нового
   чата), chat (переписка). Новый чат создаётся на сервере первым
   сообщением, до этого он существует только в виджете. */
(function () {
  "use strict";

  var root = document.getElementById("cmAssistant");
  if (!root || window.ChatModule) return;

  var API = root.dataset.api;
  var AUTHED = root.dataset.authed === "true";
  // техподдержка: список — обращения всех пользователей, «свои» сообщения —
  // ответы поддержки (is_user = false), новых чатов не создаёт
  var AGENT = root.dataset.agent === "true";
  var POLL_CHAT_MS = 3000;
  var POLL_LIST_MS = 8000;
  var POLL_PEEK_MS = 20000;   // окно свёрнуто: проверка новых сообщений
  var TYPE_MS = 18;
  var DEFAULT_TITLE = "Виртуальный помощник";

  var $ = function (sel) { return root.querySelector(sel); };
  var launcher = document.querySelector("[data-cma-open]");
  var scroller = $("[data-cma-scroll]");
  var titleEl = $("[data-cma-title]");
  var toListBtn = $("[data-cma-tolist]");
  var deleteBtn = $("[data-cma-delete]");
  var userInfoBtn = $("[data-cma-userinfo]");   // только у техподдержки
  var infoEl = $("[data-cma-info]");
  var chatsEl = $("[data-cma-chats]");
  var countEl = $("[data-cma-count]");
  var newBtn = $("[data-cma-new]");
  var limitEl = $("[data-cma-limit]");
  var emptyEl = $("[data-cma-empty]");
  var list = $("[data-cma-list]");
  var input = $("[data-cma-input]");
  var form = $("[data-cma-form]");
  var sendBtn = $("[data-cma-send]");
  var backBtn = $("[data-cma-back]");
  var foot = $("[data-cma-foot]");
  var greeting = $("[data-cma-greeting]");
  var help = $("[data-cma-help]");
  var helpText = $("[data-cma-help-text]");
  var helpLink = $("[data-cma-help-link]");

  var topics = {};
  try {
    JSON.parse(document.getElementById("cmAssistantTopics").textContent)
      .forEach(function (t) { topics[t.key] = t; });
  } catch (e) { /* пустой список тем */ }

  var state = {
    page: null,
    chats: [],
    maxChats: 5,
    chatId: null,       // null — новый чат, ещё не отправлен
    topic: null,
    chatTitle: null,    // для техподдержки — имя автора обращения
    seen: new Set(),
    timer: null,
    sending: false,
    typing: Promise.resolve(),
  };

  /* ---------------- сеть ---------------- */

  function csrf() {
    var m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.content : "";
  }

  function api(path, options) {
    options = options || {};
    options.credentials = "same-origin";
    options.headers = Object.assign({ "X-Requested-With": "XMLHttpRequest" }, options.headers || {});
    if (options.method === "POST") {
      options.headers["Content-Type"] = "application/json";
      options.headers["X-CSRFToken"] = csrf();
    }
    return fetch(API + path, options).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        return { ok: r.ok, status: r.status, data: data };
      });
    });
  }

  /* ---------------- общее ---------------- */

  function scrollDown() { scroller.scrollTop = scroller.scrollHeight; }

  function time(iso) {
    if (!iso) return "";
    return new Date(iso).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  }

  function shortDate(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    var today = new Date();
    if (d.toDateString() === today.toDateString()) return time(iso);
    return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit" });
  }

  function topicTitle(key) {
    return topics[key] ? topics[key].title : "Обращение";
  }

  function canCreate() { return !AGENT && state.chats.length < state.maxChats; }

  // сообщение «с моей стороны» — справа
  function isMine(msg) { return AGENT ? !msg.is_user : msg.is_user; }

  function pluralChats(n) {
    var m10 = n % 10, m100 = n % 100;
    if (m10 === 1 && m100 !== 11) return n + " обращение";
    if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return n + " обращения";
    return n + " обращений";
  }

  // atTop — показать начало страницы (инструкцию темы), а не конец переписки
  function showPage(name, atTop) {
    state.page = name;
    root.querySelectorAll("[data-cma-page]").forEach(function (p) {
      p.hidden = p.dataset.cmaPage !== name;
    });
    foot.hidden = name !== "chat";
    // «назад к списку» — когда список не пуст и мы не на нём
    toListBtn.hidden = name === "chats" || (state.chats.length === 0 && !AGENT);
    deleteBtn.hidden = AGENT || !(name === "chat" && state.chatId);
    if (userInfoBtn) userInfoBtn.hidden = !(name === "chat" && state.chatId);
    if (infoEl) closeInfo();
    titleEl.textContent = name !== "chat" ? DEFAULT_TITLE
      : (AGENT ? (state.chatTitle || "Обращение") : topicTitle(state.topic));

    if (name === "chat") {
      setTimeout(function () {
        input.focus({ preventScroll: true });
        if (atTop) scroller.scrollTop = 0; else scrollDown();
      }, 50);
    } else {
      scroller.scrollTop = 0;
    }
    startPolling();
  }

  /* ---------------- список чатов ---------------- */

  function loadChats() {
    return api("/chats").then(function (res) {
      if (!res.ok || !Array.isArray(res.data.chats)) return false;
      state.chats = res.data.chats;
      state.maxChats = res.data.max_chats || state.maxChats;
      renderChats();
      return true;
    }).catch(function () { return false; });
  }

  function renderChats() {
    chatsEl.innerHTML = "";
    state.chats.forEach(function (c) {
      var li = document.createElement("li");
      li.className = "cma-chat" + (c.unread ? " has-unread" : "");

      var open = document.createElement("button");
      open.type = "button";
      open.className = "cma-chat-open";
      open.addEventListener("click", function () { openChat(c.id, c.topic, c.title); });

      var top = document.createElement("span");
      top.className = "cma-chat-top";
      var name = document.createElement("span");
      name.className = "cma-chat-title";
      name.textContent = c.title;
      var when = document.createElement("span");
      when.className = "cma-chat-time";
      when.textContent = shortDate(c.updated_at);
      top.append(name, when);
      open.appendChild(top);
      if (c.subtitle) {
        var sub = document.createElement("span");
        sub.className = "cma-chat-topic";
        sub.textContent = c.subtitle;
        open.appendChild(sub);
      }

      var bottom = document.createElement("span");
      bottom.className = "cma-chat-bottom";
      var preview = document.createElement("span");
      preview.className = "cma-chat-preview";
      preview.textContent = (c.mine ? "Вы: " : "") + (c.preview || "Нет сообщений");
      bottom.appendChild(preview);
      if (c.unread) {
        var badge = document.createElement("span");
        badge.className = "cma-badge";
        badge.textContent = c.unread;
        badge.setAttribute("aria-label", "Новых сообщений: " + c.unread);
        bottom.appendChild(badge);
      }
      open.appendChild(bottom);
      li.appendChild(open);

      // удалять может только автор обращения
      if (!AGENT) {
        var del = document.createElement("button");
        del.type = "button";
        del.className = "cma-chat-del";
        del.setAttribute("aria-label", "Удалить чат «" + c.title + "»");
        del.title = "Удалить чат";
        del.innerHTML = deleteBtn.innerHTML;
        del.addEventListener("click", function () { askRemove(c.id); });
        li.appendChild(del);
      }
      chatsEl.appendChild(li);
    });

    if (AGENT) {
      var unread = state.chats.filter(function (c) { return c.unread; }).length;
      countEl.textContent = unread ? "ждут ответа: " + unread : pluralChats(state.chats.length);
      emptyEl.hidden = state.chats.length > 0;
      return;
    }
    countEl.textContent = state.chats.length + " из " + state.maxChats;
    newBtn.disabled = !canCreate();
    limitEl.hidden = canCreate();
    limitEl.textContent = "Можно вести не больше " + state.maxChats + " чатов. Удалите ненужный, чтобы создать новый.";
  }

  function showHome() {
    resetChat();
    return loadChats().then(function () {
      showPage(AGENT || state.chats.length ? "chats" : "topics");
    });
  }

  /* ---- подтверждение удаления внутри окна ---- */
  var confirmEl = $("[data-cma-confirm]");
  var confirmOk = $("[data-cma-confirm-ok]");
  var confirmErr = $("[data-cma-confirm-error]");
  var confirmId = null;
  var confirmReturn = null;   // куда вернуть фокус

  function askRemove(id) {
    confirmId = id;
    confirmReturn = document.activeElement;
    confirmErr.hidden = true;
    confirmOk.disabled = false;
    confirmEl.hidden = false;
    requestAnimationFrame(function () { confirmEl.classList.add("is-open"); });
    $("[data-cma-confirm-cancel]").focus();
  }

  function closeConfirm() {
    if (confirmEl.hidden) return false;
    confirmEl.classList.remove("is-open");
    confirmEl.hidden = true;
    confirmId = null;
    if (confirmReturn && document.contains(confirmReturn)) confirmReturn.focus();
    return true;
  }

  function removeChat() {
    if (confirmId == null) return;
    confirmOk.disabled = true;
    api("/" + confirmId + "/end", { method: "POST" }).then(function (res) {
      if (!res.ok) throw new Error(res.data.error || "Не удалось удалить чат.");
      closeConfirm();
      showHome();
    }).catch(function (e) {
      confirmErr.textContent = e && e.message && e.message !== "Failed to fetch"
        ? e.message : "Нет связи с сервером. Попробуйте ещё раз.";
      confirmErr.hidden = false;
      confirmOk.disabled = false;
    });
  }

  /* ---------------- переписка ---------------- */

  /* ---- разделители дат: перед первым сообщением и при смене дня ---- */
  var MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
                "августа", "сентября", "октября", "ноября", "декабря"];

  function dayKey(iso) {
    var d = new Date(iso);
    return d.getFullYear() + "-" + d.getMonth() + "-" + d.getDate();
  }

  function dayLabel(iso) {
    var d = new Date(iso);
    var label = d.getDate() + " " + MONTHS[d.getMonth()];
    return d.getFullYear() === new Date().getFullYear() ? label : label + " " + d.getFullYear();
  }

  // последний день, для которого уже стоит разделитель
  function lastDay() {
    var seps = list.querySelectorAll(".cma-day");
    return seps.length ? seps[seps.length - 1].dataset.day : null;
  }

  function daySeparator(iso) {
    var key = dayKey(iso);
    if (key === lastDay()) return;
    var sep = document.createElement("div");
    sep.className = "cma-day";
    sep.dataset.day = key;
    var pill = document.createElement("span");
    pill.textContent = dayLabel(iso);
    sep.appendChild(pill);
    list.appendChild(sep);
  }

  // убрать разделитель, если после него не осталось сообщений
  function dropEmptySeparator() {
    var last = list.lastElementChild;
    if (last && last.classList.contains("cma-day")) last.remove();
  }

  function bubble(msg, opts) {
    opts = opts || {};
    if (msg.created_at) daySeparator(msg.created_at);
    var row = document.createElement("div");
    var mine = opts.mine != null ? opts.mine : isMine(msg);
    row.className = "cma-msg " + (mine ? "cma-msg--user" : "cma-msg--bot") + (opts.cls ? " " + opts.cls : "");
    if (msg.id != null) row.dataset.id = msg.id;
    var b = document.createElement("div");
    b.className = "cma-bubble";
    var text = document.createElement("div");
    text.className = "cma-text";
    b.appendChild(text);
    if (msg.created_at) {
      var t = document.createElement("div");
      t.className = "cma-time";
      t.textContent = time(msg.created_at);
      b.appendChild(t);
    }
    row.appendChild(b);
    list.appendChild(row);
    if (opts.typewrite) return typewrite(text, msg.content);
    text.textContent = msg.content;
    scrollDown();
    return Promise.resolve();
  }

  function typewrite(el, content) {
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { el.textContent = content; scrollDown(); return Promise.resolve(); }
    return new Promise(function (resolve) {
      var i = 0;
      (function step() {
        i = Math.min(content.length, i + 2);
        el.textContent = content.slice(0, i);
        scrollDown();
        if (i < content.length) setTimeout(step, TYPE_MS);
        else resolve();
      })();
    });
  }

  function notice(text) {
    bubble({ content: text }, { cls: "cma-msg--notice", mine: false });
  }

  // fresh — новый чат: инструкция темы и кнопка «другая тема»;
  // открытый существующий — только приветствие.
  function setGreeting(fresh) {
    var t = state.topic ? topics[state.topic] : null;
    if (AGENT) {
      help.hidden = true;
      backBtn.hidden = true;
      greeting.innerHTML = "";
      var who = document.createElement("strong");
      who.textContent = state.chatTitle || "пользователя";
      var what = document.createElement("strong");
      what.textContent = topicTitle(state.topic);
      greeting.append("Обращение ", who, " по теме «", what,
        "». Ваш ответ пользователь увидит здесь и в уведомлениях.");
      return;
    }
    var showHelp = fresh && t && t.help;
    help.hidden = !showHelp;
    if (showHelp) {
      helpText.textContent = t.help;
      helpLink.hidden = !t.help_url;
      if (t.help_url) helpLink.href = t.help_url;
    }

    greeting.innerHTML = "";
    if (showHelp) {
      greeting.append("Не получилось? Напишите вопрос — ответ появится здесь и в уведомлениях.");
    } else {
      var s = document.createElement("strong");
      s.textContent = topicTitle(state.topic);
      greeting.append("Вы выбрали тему «", s,
        "». Напишите ваш вопрос — ответ появится здесь и в уведомлениях.");
    }
    backBtn.hidden = !fresh;
  }

  function renderFresh(messages) {
    messages.filter(function (m) { return !state.seen.has(m.id); }).forEach(function (m) {
      state.seen.add(m.id);
      if (isMine(m)) {
        // своё сообщение уже на экране как черновик — подменяем id
        var draft = list.querySelector(".cma-msg--draft");
        if (draft) { draft.classList.remove("cma-msg--draft"); draft.dataset.id = m.id; return; }
        bubble(m);
      } else {
        state.typing = state.typing.then(function () { return bubble(m, { typewrite: true }); });
      }
    });
  }

  function loadMessages(initial) {
    var id = state.chatId;
    if (!id) return Promise.resolve();
    return api("/" + id + "/messages").then(function (res) {
      if (id !== state.chatId) return;            // успели переключиться
      if (res.status === 404 || res.status === 403) { showHome(); return; }   // чат удалён
      if (!res.ok || !Array.isArray(res.data)) return;
      if (initial) res.data.forEach(function (m) { state.seen.add(m.id); bubble(m); });
      else renderFresh(res.data);
    }).catch(function () {});
  }

  /* ---- техподдержка: сведения об авторе обращения ---- */
  var infoBody = $("[data-cma-info-body]");
  var infoReq = 0;

  function fullDate(iso) {
    if (!iso) return "";
    return new Date(iso).toLocaleString("ru-RU", {
      day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
    });
  }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function link(href, text) {
    var a = el("a", "cma-info-link", text);
    a.href = href;
    return a;
  }

  // таблица «поле — значение»; пустые значения пропускаются
  function fields(rows) {
    var dl = el("dl", "cma-info-fields");
    rows.forEach(function (r) {
      var v = r[1];
      if (v == null || v === "" || (Array.isArray(v) && !v.length)) return;
      dl.appendChild(el("dt", null, r[0]));
      var dd = el("dd");
      if (v instanceof Node) dd.appendChild(v);
      else dd.textContent = Array.isArray(v) ? v.join(", ") : v;
      dl.appendChild(dd);
    });
    return dl;
  }

  function section(title, extra) {
    var s = el("section", "cma-info-section");
    var h = el("h3", "cma-info-h", title);
    if (extra) h.appendChild(el("span", "cma-info-count", extra));
    s.appendChild(h);
    return s;
  }

  function tag(text, cls) { return el("span", "cma-tag" + (cls ? " " + cls : ""), text); }

  function renderInfo(d) {
    infoBody.innerHTML = "";
    var u = d.user;

    var s = section("Пользователь");
    var who = el("div", "cma-info-who");
    who.appendChild(el("div", "cma-info-name", u.name));
    if (u.post) who.appendChild(el("div", "cma-info-sub", u.post));
    var tags = el("div", "cma-info-tags");
    if (!u.is_active) tags.appendChild(tag("Учётная запись отключена", "cma-tag--danger"));
    if (u.is_cabinet_owner) tags.appendChild(tag("Ответственный за кабинет"));
    if (u.is_verified) tags.appendChild(tag("ЭЦП подтверждена"));
    if (tags.childNodes.length) who.appendChild(tags);
    s.appendChild(who);
    s.appendChild(fields([
      ["Логин", u.login],
      ["Email", u.email && link("mailto:" + u.email, u.email)],
      ["Телефон", u.telephone && link("tel:" + u.telephone.replace(/[^\d+]/g, ""), u.telephone)],
      ["Роль в организации", u.role],
      ["Подразделение", u.department],
      ["Системные роли", u.system_roles],
      ["Зарегистрирован", fullDate(u.registered_at)],
      ["Последняя активность", fullDate(u.last_active_at)],
    ]));
    infoBody.appendChild(s);

    var o = d.organization;
    s = section("Организация");
    if (!o) {
      s.appendChild(el("p", "cma-note cma-info-empty", "Пользователь не привязан к организации."));
    } else {
      var head = el("div", "cma-info-who");
      head.appendChild(el("div", "cma-info-name", o.name || o.short_name || "Без названия"));
      if (o.short_name && o.name) head.appendChild(el("div", "cma-info-sub", o.short_name));
      if (!o.is_active) head.appendChild(el("div", "cma-info-tags")).appendChild(tag("Организация отключена", "cma-tag--danger"));
      s.appendChild(head);
      s.appendChild(fields([
        ["УНП", o.ynp],
        ["ОКПО", o.okpo],
        ["Профиль", o.profiles],
        ["Регион", o.region],
        ["Министерство", o.ministry],
        ["Адрес", o.address],
        ["Статус в ЕГР", o.egr_status && (o.egr_status + (o.egr_checked_at ? " (сверено " + fullDate(o.egr_checked_at) + ")" : ""))],
      ]));
    }
    infoBody.appendChild(s);

    var c = d.colleagues;
    if (c) {
      s = section("Сотрудники организации", String(c.items.length) + (c.truncated ? "+" : ""));
      var ul = el("ul", "cma-people");
      c.items.forEach(function (p) {
        var li = el("li", "cma-person" + (p.is_active ? "" : " is-inactive"));
        var top = el("div", "cma-person-top");
        top.appendChild(el("span", "cma-person-name", p.name));
        if (p.is_author) top.appendChild(tag("автор обращения", "cma-tag--accent"));
        if (!p.is_active) top.appendChild(tag("отключён", "cma-tag--danger"));
        li.appendChild(top);
        var meta = [p.role, p.post].filter(Boolean).join(" · ");
        if (p.is_cabinet_owner) meta = (meta ? meta + " · " : "") + "ответственный за кабинет";
        if (meta) li.appendChild(el("div", "cma-person-meta", meta));
        var contacts = el("div", "cma-person-meta");
        if (p.email) contacts.appendChild(link("mailto:" + p.email, p.email));
        else if (p.login) contacts.appendChild(document.createTextNode("логин: " + p.login));
        if (p.telephone) {
          if (contacts.childNodes.length) contacts.appendChild(document.createTextNode(" · "));
          contacts.appendChild(link("tel:" + p.telephone.replace(/[^\d+]/g, ""), p.telephone));
        }
        if (contacts.childNodes.length) li.appendChild(contacts);
        ul.appendChild(li);
      });
      s.appendChild(ul);
      if (c.truncated) s.appendChild(el("p", "cma-note", "Показаны первые " + c.items.length + " сотрудников."));
      infoBody.appendChild(s);
    }
  }

  function openInfo() {
    if (!infoEl || !state.chatId) return;
    var req = ++infoReq;
    infoBody.innerHTML = "";
    infoBody.appendChild(el("p", "cma-note cma-info-empty", "Загрузка…"));
    infoEl.hidden = false;
    requestAnimationFrame(function () { infoEl.classList.add("is-open"); });
    $("[data-cma-info-close]").focus();
    api("/" + state.chatId + "/user-info").then(function (res) {
      if (req !== infoReq) return;
      if (!res.ok) throw new Error(res.data && res.data.error);
      renderInfo(res.data);
    }).catch(function (e) {
      if (req !== infoReq) return;
      infoBody.innerHTML = "";
      infoBody.appendChild(el("p", "cma-note cma-info-empty",
        (e && e.message && e.message !== "Failed to fetch") ? e.message : "Не удалось загрузить сведения. Попробуйте ещё раз."));
    });
  }

  function closeInfo() {
    if (!infoEl || infoEl.hidden) return false;
    infoReq++;
    infoEl.classList.remove("is-open");
    infoEl.hidden = true;
    if (userInfoBtn && !userInfoBtn.hidden) userInfoBtn.focus();
    return true;
  }

  function resetChat() {
    state.chatId = null;
    state.topic = null;
    state.chatTitle = null;
    state.seen = new Set();
    state.typing = Promise.resolve();
    list.innerHTML = "";
    input.value = "";
    autosize();
  }

  function openChat(id, topic, title) {
    resetChat();
    state.chatId = id;
    state.topic = topic;
    state.chatTitle = title;
    setGreeting(false);
    showPage("chat");
    loadMessages(true);
  }

  function startNewChat() {
    if (!canCreate()) return;
    resetChat();
    showPage("topics");
  }

  function pickTopic(key) {
    var t = topics[key];
    if (!t || !t.enabled) return;
    resetChat();
    state.topic = key;
    setGreeting(true);
    showPage("chat", !!t.help);
  }

  function autosize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 120) + "px";
  }

  function send() {
    var content = input.value.trim();
    if (!content) {
      input.classList.remove("cma-shake");
      void input.offsetWidth;
      input.classList.add("cma-shake");
      input.focus();
      return;
    }
    if (state.sending) return;
    state.sending = true;
    sendBtn.disabled = true;
    backBtn.hidden = true;

    bubble({ content: content, created_at: new Date().toISOString() }, { cls: "cma-msg--draft", mine: true });
    input.value = "";
    autosize();

    var payload = state.chatId ? { content: content, chat_id: state.chatId }
                               : { content: content, chat_type: state.topic };
    function restore(text) {
      var draft = list.querySelector(".cma-msg--draft");
      if (draft) { draft.remove(); dropEmptySeparator(); }
      input.value = content;
      autosize();
      notice(text);
    }

    api("/send-message", { method: "POST", body: JSON.stringify(payload) })
      .then(function (res) {
        if (!res.ok || !res.data.success) {
          restore(res.data.error || "Не удалось отправить сообщение. Попробуйте ещё раз.");
          return;
        }
        var created = !state.chatId;
        state.chatId = res.data.chat_id;
        if (created) {
          deleteBtn.hidden = false;
          loadChats().then(function () { toListBtn.hidden = false; });
          // опрос не шёл: пока чата не было, ждать ответов было неоткуда
          startPolling();
        }
        return loadMessages(false);
      })
      .catch(function () { restore("Нет связи с сервером. Проверьте подключение и попробуйте снова."); })
      .then(function () {
        state.sending = false;
        sendBtn.disabled = false;
      });
  }

  /* ---------------- опрос сервера ---------------- */

  function startPolling() {
    stopPolling();
    if (root.hidden) return;
    if (state.page === "chat" && state.chatId) {
      state.timer = setInterval(function () { if (!document.hidden) loadMessages(false); }, POLL_CHAT_MS);
    } else if (state.page === "chats") {
      state.timer = setInterval(function () { if (!document.hidden) loadChats(); }, POLL_LIST_MS);
    }
  }
  function stopPolling() {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
  }

  /* ---------------- открыть / закрыть ---------------- */

  function reveal() {
    if (!root.hidden) return false;
    root.hidden = false;
    requestAnimationFrame(function () { root.classList.add("is-open"); });
    if (launcher) launcher.hidden = true;
    hidePeek(true);
    return true;
  }

  function open() {
    if (!reveal() || !AUTHED) return;
    if (state.page === "chat" && state.chatId) { startPolling(); loadMessages(false); }
    else showHome();
  }

  function close() {
    if (confirmEl) closeConfirm();
    if (infoEl) closeInfo();
    root.classList.remove("is-open");
    stopPolling();
    setTimeout(function () { root.hidden = true; }, 200);
    if (launcher) launcher.hidden = false;
    schedulePeek(POLL_PEEK_MS);
  }

  /* ---- пузырь с новым сообщением над свёрнутой кнопкой ----
     Пока окно закрыто, раз в POLL_PEEK_MS спрашиваем список чатов. Если
     последнее сообщение в каком-то чате — от другой стороны и ещё не
     прочитано, показываем его над кнопкой. Пузырь висит, пока его не
     откроют или не скроют крестиком; скрытое сообщение больше не всплывает. */
  var peek = document.querySelector("[data-cma-peek]");
  var PEEK_KEY = "cma-peek-dismissed";
  var peekChat = null;
  var peekTimer = null;

  function peekKey(c) { return c.id + ":" + c.updated_at; }

  function dismissedKey() {
    try { return localStorage.getItem(PEEK_KEY); } catch (e) { return null; }
  }

  function hidePeek(remember) {
    if (!peek) return;
    if (remember && peekChat) {
      try { localStorage.setItem(PEEK_KEY, peekKey(peekChat)); } catch (e) { /* приватный режим */ }
    }
    peek.classList.remove("is-shown");
    peek.hidden = true;
    peekChat = null;
  }

  function showPeek(c) {
    var same = peekChat && peekKey(peekChat) === peekKey(c);
    peekChat = c;
    if (same) return;
    peek.querySelector("[data-cma-peek-title]").textContent =
      AGENT ? c.title + (c.subtitle ? " · " + c.subtitle : "") : "Ответ поддержки · " + c.title;
    peek.querySelector("[data-cma-peek-text]").textContent = c.preview;
    peek.querySelector("[data-cma-peek-time]").textContent = shortDate(c.updated_at);
    peek.classList.remove("is-shown");
    peek.hidden = false;
    void peek.offsetWidth;                       // перезапустить анимацию
    peek.classList.add("is-shown");
  }

  function checkPeek() {
    if (!peek || !root.hidden || document.hidden) return Promise.resolve();
    return api("/chats").then(function (res) {
      if (!res.ok || !Array.isArray(res.data.chats) || !root.hidden) return;
      var fresh = res.data.chats
        .filter(function (c) { return c.unread > 0 && !c.mine && c.preview; })
        .sort(function (a, b) { return (b.updated_at || "").localeCompare(a.updated_at || ""); })[0];
      if (fresh && peekKey(fresh) !== dismissedKey()) showPeek(fresh);
      else if (peekChat && !fresh) hidePeek(false);
    }).catch(function () {});
  }

  function schedulePeek(delay) {
    if (!peek) return;
    clearTimeout(peekTimer);
    peekTimer = setTimeout(function () {
      if (!root.hidden) return;                  // окно открыто — опрос не нужен
      checkPeek().then(function () { schedulePeek(POLL_PEEK_MS); });
    }, delay);
  }

  if (peek && AUTHED) {
    peek.querySelector("[data-cma-peek-open]").addEventListener("click", function () {
      var c = peekChat;
      if (!c) return open();
      reveal();
      openChat(c.id, c.topic, c.title);
    });
    peek.querySelector("[data-cma-peek-close]").addEventListener("click", function () { hidePeek(true); });
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && root.hidden) schedulePeek(0);
    });
    schedulePeek(1500);
  }

  /* ---------------- события ---------------- */

  if (launcher) launcher.addEventListener("click", open);
  $("[data-cma-close]").addEventListener("click", close);
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape" || root.hidden || !root.contains(document.activeElement)) return;
    if (confirmEl && closeConfirm()) return;
    if (infoEl && closeInfo()) return;
    close();
  });

  if (AUTHED) {
    root.querySelectorAll("[data-cma-topic]").forEach(function (btn) {
      btn.addEventListener("click", function () { pickTopic(btn.dataset.cmaTopic); });
    });
    if (newBtn) newBtn.addEventListener("click", startNewChat);
    toListBtn.addEventListener("click", showHome);
    deleteBtn.addEventListener("click", function () { if (state.chatId) askRemove(state.chatId); });
    confirmOk.addEventListener("click", removeChat);
    if (userInfoBtn) {
      userInfoBtn.addEventListener("click", openInfo);
      $("[data-cma-info-close]").addEventListener("click", closeInfo);
    }
    $("[data-cma-confirm-cancel]").addEventListener("click", closeConfirm);
    confirmEl.addEventListener("click", function (e) { if (e.target === confirmEl) closeConfirm(); });
    // Tab не уходит из диалога
    confirmEl.addEventListener("keydown", function (e) {
      if (e.key !== "Tab") return;
      var btns = confirmEl.querySelectorAll("button:not([disabled])");
      var first = btns[0], last = btns[btns.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
    backBtn.addEventListener("click", function () { resetChat(); showPage("topics"); });
    form.addEventListener("submit", function (e) { e.preventDefault(); send(); });
    input.addEventListener("input", autosize);
    input.addEventListener("animationend", function () { input.classList.remove("cma-shake"); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
    });
  }

  /* ---- «Развернуть»: на компьютере — большое окно, на телефоне/планшете —
     весь экран (см. .cma.is-expanded в CSS). Выбор запоминается. ---- */
  (function expand() {
    var btn = $("[data-cma-expand]");
    var KEY = "cma-expanded";
    function set(on) {
      root.classList.toggle("is-expanded", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.title = on ? "Свернуть в окно" : "Развернуть";
      btn.setAttribute("aria-label", btn.title);
      try { localStorage.setItem(KEY, on ? "1" : "0"); } catch (e) { /* приватный режим */ }
    }
    var saved = false;
    try { saved = localStorage.getItem(KEY) === "1"; } catch (e) { /* приватный режим */ }
    set(saved);
    btn.addEventListener("click", function () {
      set(!root.classList.contains("is-expanded"));
      if (state.page === "chat") scrollDown();
    });
  })();

  // Любая кнопка/ссылка страницы с атрибутом data-cma-trigger открывает
  // чат (меню, профиль, ссылки в FAQ) — без встроенного onclick.
  // Фаза перехвата (true): меню приложений гасят всплытие кликов
  // (stopPropagation), и обычный обработчик на document их бы не увидел.
  document.addEventListener("click", function (e) {
    var trigger = e.target.closest && e.target.closest("[data-cma-trigger]");
    if (!trigger) return;
    e.preventDefault();
    open();
  }, true);

  window.ChatModule = {
    open: open,
    close: close,
    toggleChat: function () { root.hidden ? open() : close(); },
  };
})();
