/* Deferred bundles: the Skills table first paint never downloads the Advanced
 * or AI scripts. Each component used in a template is registered as a small
 * stable shell; the first time Vue renders it, its same-origin scripts load
 * and the real component renders inside. The shell stays registered so a
 * parent re-render never swaps the component type and loses its state.
 * Loading and failure (with retry) use the normal status and error cards. */
"use strict";

(function () {
  const Jack = window.Jackfield;
  const VueApi = window.Vue || (typeof Vue !== "undefined" ? Vue : {});
  const raw = VueApi.markRaw ? VueApi.markRaw.bind(VueApi) : ((value) => value);

  /* File -> the component names it registers, in script-load order. */
  const SCRIPTS = {
    "screen-advanced.js": ["jf-advanced-screen"],
    "ai-request.js": ["ai-confirm"],
    "ai-review-tools.js": ["ai-copy-brief", "trial-stats", "ai-compare", "ai-briefing"],
    "ai-diagnostic.js": ["ai-diagnostic"],
    "ai-center.js": ["ai-center"],
    "ai-panel.js": ["jf-ai-panel"],
    "library-tools.js": ["library-tools"],
    "screen-project-skills.js": ["jf-project-skills-screen"],
    "screen-problem-skill.js": ["jf-problem-skill-screen"],
    "screen-rules-to-skills.js": ["jf-rules-to-skills-screen"],
    "tool-center.js": ["tool-center"],
  };

  /* A file that reads globals or uses components from another deferred file. */
  const DEPENDS = {
    "ai-review-tools.js": ["ai-request.js"],
    "ai-diagnostic.js": ["ai-request.js"],
    "ai-center.js": ["ai-request.js", "ai-review-tools.js"],
    "ai-panel.js": ["ai-center.js"],
  };

  function filesFor(file) {
    const out = [];
    const visit = (name, stack) => {
      if (out.includes(name)) return;
      if (stack.includes(name)) throw new Error("Sneck: deferred script cycle at " + name);
      for (const dep of DEPENDS[name] || []) visit(dep, stack.concat(name));
      out.push(name);
    };
    visit(file, []);
    return out;
  }

  const COMPONENTS = {};
  for (const [file, names] of Object.entries(SCRIPTS)) {
    for (const name of names) COMPONENTS[name] = filesFor(file);
  }
  const DEFERRED = new Set(Object.keys(COMPONENTS));
  /* Components that are a whole route page: their loading and error states
   * use the page frame and heading; the others sit inside a page. */
  const PAGES = new Set(["jf-advanced-screen", "jf-project-skills-screen", "jf-problem-skill-screen", "jf-rules-to-skills-screen", "tool-center"]);
  const resolved = Object.create(null);
  const loading = new Map();
  const loaded = new Set();

  function loadOne(file) {
    if (loading.has(file)) return loading.get(file);
    if (typeof document === "undefined" || typeof document.createElement !== "function") {
      return Promise.reject(new Error("Sneck cannot load " + file + " outside a browser."));
    }
    let promise;
    promise = new Promise((resolve, reject) => {
      const el = document.createElement("script");
      el.src = (window.JackfieldScriptBase || "") + file; // set by the compiled page
      el.async = true;
      el.onload = () => {
        if (el.parentNode) el.parentNode.removeChild(el);
        loaded.add(file);
        resolve();
      };
      el.onerror = () => {
        if (el.parentNode) el.parentNode.removeChild(el);
        if (loading.get(file) === promise) loading.delete(file);
        reject(new Error("Sneck could not load " + file + "."));
      };
      (document.head || document.body || document.documentElement).appendChild(el);
    });
    loading.set(file, promise);
    return promise;
  }

  async function load(files) {
    for (const file of (Array.isArray(files) ? files : [files])) await loadOne(file);
  }

  /* A plain options component: Vue.h is only reached in the browser, so Node
   * contract tests can still install the app without a renderer. */
  function deferred(name, files) {
    const wrapper = {
      inheritAttrs: false,
      data() { return { lazyState: "loading", lazyResolved: null }; },
      created() {
        if (resolved[name] && files.every((file) => loaded.has(file))) {
          this.lazyResolved = raw(resolved[name]);
          this.lazyState = "ready";
        } else {
          this.loadLazy();
        }
      },
      mounted() {
        if (this.$attrs.modal) this.$refs.close?.focus({ preventScroll: true });
      },
      methods: {
        isPage() { return PAGES.has(name) && this.$attrs.page !== "recovery-extra"; },
        focusPage() {
          if (this.isPage()) this.$nextTick(() => {
            if (document.activeElement === document.body && this.$el?.isConnected) {
              this.$el.querySelector("#h1")?.focus({ preventScroll: true });
            }
          });
        },
        async loadLazy() {
          this.lazyState = "loading";
          try {
            await load(files);
          } catch {
            this.lazyState = "error";
            this.focusPage();
            return;
          }
          const component = resolved[name];
          if (!component) {
            this.lazyState = "unavailable";
            this.focusPage();
            return;
          }
          this.lazyResolved = raw(component);
          this.lazyState = "ready";
          this.focusPage();
        },
        fallbackKeys(event) {
          if (event.key === "Escape" && this.$attrs.onClose) {
            event.stopPropagation();
            this.$attrs.onClose();
          }
          if (event.key === "Tab" && this.$attrs.modal) {
            const controls = this.$el.querySelectorAll("button");
            const first = controls[0], last = controls[controls.length - 1];
            if (document.activeElement === (event.shiftKey ? first : last)) {
              event.preventDefault();
              (event.shiftKey ? last : first).focus();
            }
          }
        },
        retryLazy() {
          this.$refs.close?.focus({ preventScroll: true });
          this.loadLazy();
        },
        /* A parent template ref on a deferred component gets this shell; let
         * it reach the real component instance inside (ai-panel's center). */
        lazyInner() { return this.$refs.inner || null; },
      },
      render() {
        const h = VueApi.h;
        if (this.lazyState === "ready" && this.lazyResolved) {
          return h(this.lazyResolved, { ...this.$attrs, ref: "inner" }, this.$slots);
        }
        const page = this.isPage();
        const { id, class: frameClass, style, modal, embedded } = this.$attrs;
        const onClose = name === "jf-ai-panel" && this.$attrs.onClose;
        const close = onClose && h("button", {
          type: "button", class: "btn btn-line btn-sm", ref: "close", onClick: () => onClose(),
        }, "Close panel");
        const frame = {
          id, class: [page && "page", frameClass, onClose && "jf-panel"], style,
          onKeydown: onClose ? this.fallbackKeys : undefined,
        };
        if (modal) Object.assign(frame, { role: "dialog", "aria-modal": "true", "aria-label": "AI assist" });
        else if (onClose) Object.assign(frame, { role: embedded != null ? "region" : "complementary", "aria-label": "AI assist" });
        if (this.lazyState !== "loading") {
          const unavailable = this.lazyState === "unavailable";
          const action = h("button", {
            type: "button",
            class: page ? "btn btn-ink" : "btn btn-line btn-sm",
            onClick: unavailable ? () => window.location.reload() : () => this.retryLazy(),
          }, unavailable ? "Reload page" : "Try again");
          const message = unavailable
            ? "Sneck could not start this part of the page. Reload the page to try again."
            : "Sneck could not load this part of the page. Check that the installed files are complete, then try again.";
          if (page) {
            // The same frame as "Couldn't read your skills" (index.html).
            return h("div", frame, [
              h("h1", { class: "h1", id: "h1", tabindex: "-1" }, "Couldn't open this page"),
              h("div", { class: "state-note err", role: "alert" }, message),
              h("p", { style: "margin-top:16px" }, [action]),
            ]);
          }
          return h("div", frame, [
            close,
            h("p", { class: "state-note err", role: "alert" }, [message + " ", action]),
          ]);
        }
        // A local script usually arrives within a frame: the skeleton appears
        // only after 300 ms (jf-placeholder), so a fast load never flashes.
        return h("div", { ...frame, "data-lazy-pending": "" }, [
          close,
          h("span", { class: "sr-only", role: "status" }, "Loading…"),
          h("div", { "aria-busy": "true" }, [h(VueApi.resolveComponent("jf-placeholder"))]),
        ]);
      },
    };
    return wrapper;
  }

  Jack.register((app) => {
    const register = app.component.bind(app);
    /* A deferred script still registers its real component through the
     * ordinary register callback; capture that definition for the shell
     * instead of replacing the stable shell in the app registry. */
    app.component = (name, definition, ...rest) => {
      if (DEFERRED.has(name) && definition) {
        resolved[name] = definition;
        return app;
      }
      return register(name, definition, ...rest);
    };
    for (const [name, files] of Object.entries(COMPONENTS)) {
      register(name, deferred(name, files));
    }
  });

  Jack.lazy = { scripts: SCRIPTS, dependencies: DEPENDS, components: COMPONENTS, load };
})();
