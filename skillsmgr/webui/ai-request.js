/* What every AI request that spends tokens shares: the Send / Cancel block
 * under a preview, the preview -> send flow for a component that owns one
 * request, and saving regression prompts. */
(function () {
  const { post } = window.SkillManagerDomain;

  const egressLines = (value) => Array.isArray(value) ? value : typeof value === "string" ? [value] : [];

  const AiConfirm = {
    computed: { egressLines() { return egressLines(this.estimate?.egress); } },
    props: { estimate: Object, busy: Boolean, disabled: Boolean, send: String, label: { type: String, default: "Before sending" }, small: Boolean },
    emits: ["send", "cancel"],
    template: `<div class="ai-confirm" :role="label ? 'region' : null" :aria-label="label || null">
      <slot name="intro"></slot>
      <p v-for="(line,i) in egressLines" :key="i" class="tp-fine">{{ line }}</p>
      <slot></slot>
      <div class="tp-acts"><button :class="['btn', 'btn-ink', { 'btn-sm': small }]" :disabled="busy || disabled" @click="$emit('send')">{{ send }}</button><button :class="['btn', 'btn-line', { 'btn-sm': small }]" :disabled="busy" @click="$emit('cancel')">Cancel</button></div>
    </div>`,
  };

  /* For a component that owns one previewed request. It supplies `inputKey`
   * (a computed of everything that goes into the request), `requestBody(estimate)`
   * and optionally `canRequest`; the send goes out only after a preview of the
   * same inputs, and an answer for changed inputs is dropped. */
  const confirmedRequest = (url) => ({
    data() { return { estimate: null, result: null, key: "", busy: false, error: "" }; },
    computed: { canRequest() { return true; } },
    methods: {
      egressLines,
      async request(estimate) {
        if (this.busy || !this.canRequest || (!estimate && this.key !== this.inputKey)) return;
        const key = this.inputKey;
        this.busy = true; this.error = ""; this.result = null;
        try {
          const answer = await post(url, this.requestBody(estimate));
          if (key !== this.inputKey) return;
          if (estimate) { this.estimate = answer; this.key = key; }
          else this.result = answer;
        } catch (error) { if (key === this.inputKey) this.error = error.message; }
        finally { this.busy = false; }
      },
    },
  });

  const savePromptSet = (scope, prompts, extra) => post("/api/ai/prompt-sets", { scope, prompts, ...extra });

  window.JackfieldAi = { confirmedRequest, savePromptSet, egressLines };
  window.Jackfield.register((app) => {
    app.component("ai-confirm", AiConfirm);
  });
})();
