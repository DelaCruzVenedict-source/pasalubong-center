// The one and only chat component. Everything the customer sees is inserted with textContent (never innerHTML).
(function () {
  var config = JSON.parse(document.getElementById("chat-config").textContent);
  var logEl = document.getElementById("chat-log");
  var suggestionsEl = document.getElementById("chat-suggestions");
  var form = document.getElementById("chat-form");
  var input = document.getElementById("chat-input");
  var sendBtn = document.getElementById("chat-send");
  var contextEl = document.getElementById("chat-context");
  var productNameEl = document.getElementById("chat-product-name");
  var clearBtn = document.getElementById("chat-clear-product");

  // ---- state (see docs/DATA_DICTIONARY.md 5.7) ------------------------------------------------------
  var selectedProduct = config.product;          // {id, name} or null
  var messages = [];                              // [{role, content}]
  var isLoading = false;
  var errorMessage = null;
  var sessionId = getSessionId();

  function newUuid() {
    if (window.crypto && crypto.randomUUID) { return crypto.randomUUID(); }
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
      var r = Math.random() * 16 | 0; return (c === "x" ? r : (r & 3 | 8)).toString(16);
    });
  }
  function getSessionId() {
    try {
      var id = sessionStorage.getItem("pc_session");
      if (!id) { id = newUuid(); sessionStorage.setItem("pc_session", id); }
      return id;
    } catch (e) { return newUuid(); }
  }
  function loadMessages() {
    try { var saved = JSON.parse(sessionStorage.getItem("pc_messages") || "[]"); return Array.isArray(saved) ? saved : []; }
    catch (e) { return []; }
  }
  function saveMessages() {
    try { sessionStorage.setItem("pc_messages", JSON.stringify(messages.slice(-30))); } catch (e) { /* ignore */ }
  }

  // ---- rendering -------------------------------------------------------------------------------------
  function bubble(role, text) {
    var div = document.createElement("div");
    div.className = "bubble " + (role === "user" ? "bubble-user" : "bubble-ai");
    div.textContent = text;
    logEl.appendChild(div);
    scrollDown();
    return div;
  }
  function scrollDown() { logEl.scrollTop = logEl.scrollHeight; }

  function renderAll() {
    logEl.textContent = "";
    bubble("assistant", config.greeting);
    messages.forEach(function (m) { bubble(m.role, m.content); });
    renderContext();
    renderSuggestions();
  }

  function renderContext() {
    if (selectedProduct) {
      productNameEl.textContent = selectedProduct.name;
      contextEl.removeAttribute("hidden");
    } else {
      contextEl.setAttribute("hidden", "");
    }
  }

  function renderSuggestions() {
    suggestionsEl.textContent = "";
    if (messages.length > 0) { return; }
    var list = config.suggestions.slice();
    list.forEach(function (text) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "chip"; b.textContent = text;
      b.addEventListener("click", function () { send(text); });
      suggestionsEl.appendChild(b);
    });
  }

  var typingEl = null;
  function setLoading(on) {
    isLoading = on;
    sendBtn.disabled = on;
    if (on) {
      typingEl = document.createElement("div");
      typingEl.className = "bubble bubble-ai typing";
      typingEl.setAttribute("aria-label", "The assistant is typing");
      typingEl.innerHTML = "<span></span><span></span><span></span>"; // static markup, no user data
      logEl.appendChild(typingEl);
      scrollDown();
    } else if (typingEl) {
      typingEl.remove(); typingEl = null;
    }
  }

  function showError(retryFn) {
    var div = document.createElement("div");
    div.className = "bubble bubble-error";
    var span = document.createElement("span");
    span.textContent = errorMessage || "Sorry, something went wrong. Please try again.";
    var retry = document.createElement("button");
    retry.type = "button"; retry.className = "retry"; retry.textContent = "Retry";
    retry.addEventListener("click", function () { div.remove(); retryFn(); });
    div.appendChild(span); div.appendChild(retry);
    logEl.appendChild(div);
    scrollDown();
  }

  // ---- talking to the server ---------------------------------------------------------------------------
  function request() {
    setLoading(true);
    errorMessage = null;
    return fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        messages: messages.slice(-10),
        productId: selectedProduct ? selectedProduct.id : null,
        sessionId: sessionId
      })
    }).then(function (resp) {
      return resp.json().catch(function () { return {}; }).then(function (data) {
        if (!resp.ok) { throw new Error(data.error || "Sorry, something went wrong. Please try again."); }
        return data;
      });
    }).then(function (data) {
      setLoading(false);
      messages.push({ role: "assistant", content: data.reply });
      saveMessages();
      bubble("assistant", data.reply);
    }).catch(function (err) {
      setLoading(false);
      errorMessage = err && err.message ? err.message : null;
      showError(request);
    });
  }

  function send(text) {
    text = (text || "").trim();
    if (!text || isLoading) { return; }
    if (text.length > config.maxLength) { text = text.slice(0, config.maxLength); }
    messages.push({ role: "user", content: text });
    saveMessages();
    suggestionsEl.textContent = "";
    bubble("user", text);
    input.value = "";
    autoGrow();
    request();
  }

  // ---- events ---------------------------------------------------------------------------------------------
  form.addEventListener("submit", function (e) { e.preventDefault(); send(input.value); });
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input.value); }
  });
  function autoGrow() { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 120) + "px"; }
  input.addEventListener("input", autoGrow);

  clearBtn.addEventListener("click", function () {
    selectedProduct = null;
    renderContext();
    if (window.history && history.replaceState) { history.replaceState(null, "", "/chat"); }
    if (messages.length === 0) {
      config.suggestions = ["What products do you sell?", "What's a good gift under 300 pesos?",
                            "Where is the store located?", "What are your opening hours?"];
      renderSuggestions();
    }
  });

  // ---- start ------------------------------------------------------------------------------------------------
  messages = loadMessages();
  renderAll();
  if (selectedProduct && !input.value) {
    input.value = config.intent === "buy" ? "I'd like to buy " + selectedProduct.name
                                          : "Tell me about " + selectedProduct.name;
    autoGrow();
  }
  input.focus();
})();
