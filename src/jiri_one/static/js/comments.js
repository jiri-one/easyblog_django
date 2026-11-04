(() => {
  const widget = document.getElementById("comment-turnstile");
  if (!widget) return;

  const form = document.getElementById("comment-form");
  const status = document.getElementById("comment-verification-status");
  const retry = document.getElementById("comment-verification-retry");
  const waiting = "Probíhá automatické ověření proti spamu…";
  let widgetId = null;
  let verified = false;
  let script = null;
  let loadTimer;

  function show(message, canRetry = false) {
    status.textContent = message;
    retry.hidden = !canRetry;
  }

  function failed() {
    verified = false;
    show("Ověření se nepodařilo načíst nebo dokončit. Zkuste je znovu; případně povolte challenges.cloudflare.com. Text komentáře zůstává ve formuláři.", true);
  }

  function renderWidget() {
    clearTimeout(loadTimer);
    if (widgetId !== null) return;
    try {
      widgetId = window.turnstile.render(widget, {
        sitekey: widget.dataset.sitekey,
        action: widget.dataset.action,
        appearance: "interaction-only",
        language: "cs",
        theme: "auto",
        size: widget.clientWidth < 300 ? "compact" : "flexible",
        "refresh-expired": "auto",
        "refresh-timeout": "auto",
        callback: () => {
          verified = true;
          show("Ověření proti spamu proběhlo úspěšně.");
        },
        "error-callback": () => {
          failed();
          return true;
        },
        "expired-callback": () => {
          verified = false;
          show("Platnost ověření vypršela. Probíhá nové ověření…", true);
        },
        "timeout-callback": () => {
          verified = false;
          show("Ověření trvalo příliš dlouho. Zkuste je znovu.", true);
        },
        "unsupported-callback": failed,
      });
    } catch {
      failed();
    }
  }

  function load() {
    script?.remove();
    clearTimeout(loadTimer);
    show(waiting);
    script = document.createElement("script");
    script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=commentTurnstileLoaded";
    script.async = true;
    script.onerror = failed;
    loadTimer = setTimeout(failed, 15000);
    document.head.appendChild(script);
  }

  window.commentTurnstileLoaded = renderWidget;

  retry.addEventListener("click", () => {
    verified = false;
    show(waiting);
    if (widgetId !== null && window.turnstile) {
      window.turnstile.reset(widgetId);
    } else {
      load();
    }
  });

  form.addEventListener("submit", (event) => {
    if (verified && window.turnstile && !window.turnstile.isExpired(widgetId)) return;
    event.preventDefault();
    show("Před odesláním prosím dokončete ověření proti spamu. Text komentáře zůstává ve formuláři.", true);
  });

  window.addEventListener("pageshow", (event) => {
    if (event.persisted && widgetId !== null && window.turnstile) {
      verified = false;
      show(waiting);
      window.turnstile.reset(widgetId);
    }
  });

  load();
})();
