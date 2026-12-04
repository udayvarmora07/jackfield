/* Browser preferences: the storage keys, the allowed values, and the first-paint
   bootstrap. Loaded before styles.css and by every later script as
   window.JackfieldPrefs; no inline script or build step is required. Vue owns
   live listeners after mount. */
(function () {
  "use strict";

  var KEYS = {
    theme: "skillsmgr-theme",
    textSize: "skillsmgr-text-size",
    locale: "skillsmgr-locale",
    firstTable: "jackfield-first-table",
    lastLibraryBackup: "jackfield-last-library-backup",
    historyName: "skillsmgr-history-name",
    historyScope: "skillsmgr-history-scope",
    externalScan: "skillsmgr-external-scan",
    documentBaseline: "skillsmgr-document-baseline-v1",
    aiTarget: "skillsmgr-ai-target"  // sessionStorage; every other key is localStorage
  };
  var CHOICES = {
    theme: ["system", "light", "dark"],
    textSize: ["standard", "large"],
    locale: ["system", "en-US", "en-GB", "en-IN"]
  };
  var DEFAULTS = { theme: "system", textSize: "standard", locale: "system" };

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

  window.JackfieldPrefs = { keys: KEYS, choices: CHOICES, read: read, write: write, get: get, set: set, apply: apply, isPreferenceKey: isPreferenceKey };
  apply();
}());
