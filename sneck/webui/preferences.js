/* Browser preferences: the storage keys, the allowed values, and the first-paint
   bootstrap. Loaded before styles.css and by every later script as
   window.SneckPrefs; no inline script or build step is required. Vue owns
   live listeners after mount. */
(function () {
  "use strict";

  var KEYS = {
    theme: "sneck-theme",
    textSize: "sneck-text-size",
    locale: "sneck-locale",
    firstTable: "sneck-first-table",
    lastLibraryBackup: "sneck-last-library-backup",
    historyName: "sneck-history-name",
    historyScope: "sneck-history-scope",
    externalScan: "sneck-external-scan",
    documentBaseline: "sneck-document-baseline-v1",
    aiTarget: "sneck-ai-target"  // sessionStorage; every other key is localStorage
  };
  var CHOICES = {
    theme: ["system", "light", "dark"],
    textSize: ["standard", "large"],
    locale: ["system", "en-US", "en-GB", "en-IN"]
  };
  var DEFAULTS = { theme: "system", textSize: "standard", locale: "system" };

  // One-time move of values saved under the keys used before the Sneck name. An
  // old key is removed only after its new key holds a value, so nothing is lost
  // when storage is full or blocked. aiTarget is a short-lived sessionStorage
  // handoff and is not carried over.
  var MOVED = {
    "jackfield-first-table": KEYS.firstTable,
    "jackfield-last-library-backup": KEYS.lastLibraryBackup,
    "skillsmgr-theme": KEYS.theme,
    "skillsmgr-text-size": KEYS.textSize,
    "skillsmgr-locale": KEYS.locale,
    "skillsmgr-history-name": KEYS.historyName,
    "skillsmgr-history-scope": KEYS.historyScope,
    "skillsmgr-external-scan": KEYS.externalScan,
    "skillsmgr-document-baseline-v1": KEYS.documentBaseline
  };
  function moveOldKeys() {
    try {
      var store = window.localStorage;
      Object.keys(MOVED).forEach(function (old) {
        var value = store.getItem(old);
        if (value === null) return;
        if (store.getItem(MOVED[old]) === null) store.setItem(MOVED[old], value);
        store.removeItem(old);
      });
    } catch (e) {
      // Blocked or full storage: defaults apply and the old values stay.
    }
  }
  moveOldKeys();
  // Private browsing and storage policy failures read as absent and write as false.
  function read(name) {
    try {
      return window.localStorage.getItem(KEYS[name]);
    } catch (e) {
      return null;
    }
  }

  function write(name, value) {
    try {
      window.localStorage.setItem(KEYS[name], value);
      return true;
    } catch (e) {
      return false;
    }
  }

  // A choice preference: the stored value when it is allowed, otherwise the default.
  function get(name) {
    var value = read(name);
    return CHOICES[name].indexOf(value) >= 0 ? value : DEFAULTS[name];
  }

  function set(name, value) {
    return CHOICES[name].indexOf(value) >= 0 && write(name, value);
  }

  // Writes the theme and text size onto the document root. A caller that holds a
  // newer in-memory value than storage (storage may be blocked) passes it in.
  function apply(theme) {
    var preference = theme || get("theme");
    var systemTheme = "light";
    try {
      systemTheme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    } catch (e) {
      // Missing matchMedia or policy failures use light as the deterministic fallback.
    }
    try {
      var root = document.documentElement;
      root.dataset.themePreference = preference;
      root.dataset.theme = preference === "system" ? systemTheme : preference;
      root.dataset.textSize = get("textSize");
    } catch (e) {
      // The document root is present in normal HTML; leave its static defaults if not.
    }
  }

  // True for a storage event key that is one of the three user preferences.
  function isPreferenceKey(key) {
    return Object.keys(CHOICES).some(function (name) { return KEYS[name] === key; });
  }

  window.SneckPrefs = { keys: KEYS, choices: CHOICES, read: read, write: write, get: get, set: set, apply: apply, isPreferenceKey: isPreferenceKey };
  apply();
}());
