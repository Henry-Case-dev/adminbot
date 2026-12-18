/* Neural Console — thin Vue 3 adapters used by the integrated admin shell.
 *
 * The prototype's standalone console was folded into the real admin shell.
 * What remains here are the reusable pieces:
 *   • NeuralFrame  — four Dead Space window variants (ResizeObserver geometry)
 *   • NeuralSelect — original Canvas UI ParticleSelect adapter
 *   • NeuralAscii  — original ascii.rest recipe renderer (static or animated)
 */
(function (root) {
  'use strict';

  var Vue = root.Vue;
  if (!Vue) return;

  // ── structural frame ─────────────────────────────────────────────────────
  var NeuralFrame = {
    name: 'NeuralFrame',
    props: {
      variant: { type: String, default: 'wide' },
      state: { type: String, default: 'normal' },
      title: { type: String, default: '' },
      titleDark: { type: Boolean, default: false }
    },
    template: [
      '<section class="nc-frame" ref="frame"',
      '         :data-variant="variant" :data-state="state">',
      '  <svg class="nc-geometry" aria-hidden="true" focusable="false"',
      '       preserveAspectRatio="none">',
      '    <path data-part="inner"></path>',
      '    <path data-part="topBand"></path>',
      '    <path data-part="bottomBand"></path>',
      '  </svg>',
      '  <h2 v-if="title" class="nc-frame__title"',
      '      :class="{ \'nc-frame__title--dark\': titleDark }">{{ title }}</h2>',
      '  <div v-if="$slots.actions" class="nc-frame__actions"><slot name="actions"></slot></div>',
      '  <div class="nc-frame__content"><slot></slot></div>',
      '</section>'
    ].join('\n'),
    mounted: function () { this.attach(); },
    beforeUnmount: function () {
      if (this._detach) this._detach();
    },
    watch: {
      variant: function () { this.attach(); }
    },
    methods: {
      attach: function () {
        var self = this;
        if (this._detach) this._detach();
        this.$nextTick(function () {
          if (!window.NeuralFrame || !self.$refs.frame) return;
          self._detach = window.NeuralFrame.attachFrame(self.$refs.frame);
        });
      }
    }
  };

  // ── original Canvas UI ParticleSelect adapter ────────────────────────────
  var NeuralSelect = {
    name: 'NeuralSelect',
    props: {
      modelValue: { default: null },
      options: { type: Array, default: function () { return []; } },
      label: { type: String, default: '' },
      placeholder: { type: String, default: 'Не выбрано' },
      disabled: { type: Boolean, default: false },
      ariaLabel: { type: String, default: '' }
    },
    emits: ['update:modelValue', 'change'],
    template: '<div class="nc-select" ref="root"></div>',
    mounted: function () { this.mountOriginal(); },
    beforeUnmount: function () { this.destroyOriginal(); },
    watch: {
      modelValue: function () {
        if (this.instance) this.instance.setOptions({ value: this.activeValue() });
      },
      options: function () {
        if (this.instance) this.instance.setOptions({
          items: this.selectItems(), value: this.activeValue()
        });
      },
      label: function () { this.pushStatic(); },
      ariaLabel: function () { this.pushStatic(); },
      placeholder: function () { this.pushStatic(); },
      disabled: function () { this.pushStatic(); }
    },
    methods: {
      selectItems: function () {
        return (this.options || []).map(function (o) {
          return {
            value: 'v:' + String(o.value),
            label: String(o.label == null ? o.value : o.label),
            disabled: !!o.disabled
          };
        });
      },
      activeValue: function () {
        var target = 'v:' + String(this.modelValue);
        var exists = (this.options || []).some(function (o) {
          return 'v:' + String(o.value) === target;
        });
        return exists ? target : null;
      },
      pushStatic: function () {
        if (!this.instance) return;
        this.instance.setOptions({
          label: '',
          ariaLabel: this.ariaLabel || this.label || this.placeholder,
          placeholder: this.placeholder,
          disabled: !!this.disabled
        });
      },
      chooseValue: function (value) {
        var v = String(value).replace(/^v:/, '');
        var match = null;
        (this.options || []).forEach(function (o) {
          if (String(o.value) === v) match = o;
        });
        if (!match) return;
        this.$emit('update:modelValue', match.value);
        this.$emit('change', match.value);
      },
      mountOriginal: function () {
        this.destroyOriginal();
        if (!window.NeuralVendor || !window.NeuralVendor.ready() || !this.$refs.root) {
          return;
        }
        var self = this;
        try {
          this.instance = window.NeuralVendor.createParticleSelect(
            { root: this.$refs.root },
            {
              items: this.selectItems(),
              value: this.activeValue(),
              label: '',
              placeholder: this.placeholder,
              ariaLabel: this.ariaLabel || this.label || this.placeholder,
              disabled: !!this.disabled,
              color: '#a9c6ff',
              mode: 'particle',
              particleSize: 3,
              spread: 0.5,
              turbulence: 0.5,
              shade: 0.5,
              speed: 1,
              swatches: false,
              side: 'auto',
              onChange: function (v) { self.chooseValue(v); }
            }
          );
        } catch (e) { this.instance = null; }
      },
      destroyOriginal: function () {
        if (this.instance) {
          try { this.instance.destroy(); } catch (e) {}
          this.instance = null;
        }
      }
    }
  };

  // ── original ascii.rest recipe renderer ──────────────────────────────────
  var NeuralAscii = {
    name: 'NeuralAscii',
    props: {
      recipe: { type: String, required: true },
      options: { type: Object, default: function () { return {}; } },
      fps: { type: Number, default: 0 },
      label: { type: String, default: '' },
      decorative: { type: Boolean, default: false }
    },
    template: [
      '<pre class="nc-ascii nc-ascii-recipe" role="img"',
      '     :aria-label="decorative ? null : (label || recipe)"',
      '     :aria-hidden="decorative ? \'true\' : null" ref="el"></pre>'
    ].join('\n'),
    mounted: function () { this.renderRecipe(); },
    beforeUnmount: function () { this.cleanup(); },
    watch: {
      recipe: function () { this.renderRecipe(); },
      options: { deep: true, handler: function () { this.renderRecipe(); } }
    },
    methods: {
      cleanup: function () {
        if (this._cleanup) {
          try { this._cleanup(); } catch (e) {}
          this._cleanup = null;
        }
      },
      renderRecipe: function () {
        this.cleanup();
        var el = this.$refs.el;
        if (!el || !window.NeuralASCII) return;
        if (this.fps > 0 && window.NeuralASCII.mount) {
          this._cleanup = window.NeuralASCII.mount(
            el, this.recipe, this.options || {}, { fps: this.fps }
          );
          return;
        }
        var text = window.NeuralASCII.frameText(
          this.recipe, 0, this.options || {}
        );
        el.textContent = text || '';
      }
    }
  };

  // ── accessible native <select> → original ParticleSelect adapter ───────
  // Keeps the real <select> in place as the value/validation/RBAC source of
  // truth (v-model, @change, :value, disabled, options, optgroups) and mounts
  // the original Canvas UI ParticleSelect trigger/menu in its natural DOM
  // slot (not at the end of body). Trigger animation never mutates the model;
  // only a real pick sets the native value and dispatches native input/change.
  var selectEnhancer = null;

  function enhanceSelects(scope) {
    if (typeof document === 'undefined' || !document.body ||
        typeof MutationObserver !== 'function' ||
        !root.NeuralVendor || !root.NeuralVendor.ready()) {
      return null;
    }
    if (selectEnhancer) {
      try { selectEnhancer.scan(); } catch (e) {}
      return selectEnhancer;
    }
    var records = new Map();
    var destroyed = false;
    var scanFrame = 0;
    var resetTimer = 0;
    var scopeEffect = null;
    var scopeEffectOpen = false;
    var scopeEffectTrigger = null;
    var labelSeq = 0;
    var hookedOptions = typeof WeakSet === 'function' ? new WeakSet() : null;
    var selectProto = root.HTMLSelectElement && root.HTMLSelectElement.prototype;
    var optionProto = root.HTMLOptionElement && root.HTMLOptionElement.prototype;
    var valueDesc = selectProto ? Object.getOwnPropertyDescriptor(selectProto, 'value') : null;
    var indexDesc = selectProto ? Object.getOwnPropertyDescriptor(selectProto, 'selectedIndex') : null;
    var optionSelectedDesc = optionProto
      ? Object.getOwnPropertyDescriptor(optionProto, 'selected') : null;

    function textOf(el) {
      return String((el && el.textContent) || '').replace(/\s+/g, ' ').trim();
    }

    function labelElement(sel) {
      try {
        if (sel.labels && sel.labels.length) return sel.labels[0];
      } catch (e0) {}
      if (sel.id) {
        try {
          var lab = document.querySelector('label[for="' +
            String(sel.id).replace(/"/g, '\\"') + '"]');
          if (lab) return lab;
        } catch (e1) {}
      }
      return sel.closest ? sel.closest('label') : null;
    }

    function deriveLabel(sel) {
      var aria = sel.getAttribute('aria-label');
      if (aria) return String(aria).trim();
      var labelledby = sel.getAttribute('aria-labelledby');
      if (labelledby) {
        var idParts = String(labelledby).trim().split(/\s+/);
        var byText = [];
        for (var bi = 0; bi < idParts.length; bi++) {
          try {
            var ref = document.getElementById(idParts[bi]);
            var rt = textOf(ref);
            if (rt) byText.push(rt);
          } catch (eRef) {}
        }
        if (byText.length) return byText.join(' ').trim();
      }
      var lab = labelElement(sel);
      if (lab) {
        var copy = lab.cloneNode(true);
        var inner = copy.querySelectorAll
          ? copy.querySelectorAll('select, .nc-native-select-root') : [];
        for (var i = 0; i < inner.length; i++) {
          if (inner[i].parentNode) inner[i].parentNode.removeChild(inner[i]);
        }
        var lt = textOf(copy);
        if (lt) return lt;
      }
      return String(sel.getAttribute('title') || '').trim();
    }

    function labelTextTarget(sel, rootEl) {
      var lab = labelElement(sel);
      if (!lab) return null;
      if (rootEl && lab.contains && lab.contains(rootEl)) {
        var kids = lab.children || [];
        for (var i = 0; i < kids.length; i++) {
          var child = kids[i];
          if (child === sel || child === rootEl) continue;
          if (child.contains && (child.contains(sel) || child.contains(rootEl))) continue;
          if (textOf(child)) return child;
        }
        return null;
      }
      return lab;
    }

    function ownerSelectOfOption(opt) {
      var p = opt && opt.parentNode;
      if (p && p.tagName === 'OPTGROUP') p = p.parentNode;
      return p && p.tagName === 'SELECT' ? p : null;
    }

    function hookOption(opt) {
      if (!opt || !optionSelectedDesc || !optionSelectedDesc.get ||
          !optionSelectedDesc.set || !hookedOptions) return;
      if (opt.__ncSelectedHook || hookedOptions.has(opt)) {
        try { hookedOptions.add(opt); } catch (e0) {}
        return;
      }
      try {
        hookedOptions.add(opt);
        try {
          Object.defineProperty(opt, '__ncSelectedHook', {
            configurable: true, enumerable: false, value: true
          });
        } catch (eMark) {}
        Object.defineProperty(opt, 'selected', {
          configurable: true,
          enumerable: false,
          get: function () { return optionSelectedDesc.get.call(this); },
          set: function (v) {
            optionSelectedDesc.set.call(this, v);
            var sel = ownerSelectOfOption(this);
            var rec = sel ? records.get(sel) : null;
            if (rec) syncContent(rec);
          }
        });
      } catch (e1) {}
    }

    function unhookOptions(sel) {
      var opts = sel && sel.options;
      if (!opts) return;
      for (var i = 0; i < opts.length; i++) {
        try {
          if (opts[i].__ncSelectedHook) {
            delete opts[i].selected;
            delete opts[i].__ncSelectedHook;
          }
        } catch (e) {}
      }
    }

    function readItems(sel) {
      var out = [];
      var opts = sel.options || [];
      for (var i = 0; i < opts.length; i++) {
        var o = opts[i];
        if (!o || o.hidden) continue;
        var val = String(o.value);
        var label = String(o.label || o.textContent || val).replace(/\s+/g, ' ').trim();
        var groupParent = o.parentNode && o.parentNode.tagName === 'OPTGROUP'
          ? o.parentNode : null;
        var group = groupParent
          ? String(groupParent.label || '').replace(/\s+/g, ' ').trim() : '';
        var disabled = !!o.disabled || !!(groupParent && groupParent.disabled);
        if (!label) label = val;
        hookOption(o);
        out.push({
          value: val,
          label: label,
          disabled: disabled,
          group: group
        });
      }
      return out;
    }

    function activeValue(sel, items) {
      if (!items.length) return null;
      var idx = sel.selectedIndex;
      if (idx == null || idx < 0) return null;
      var v = sel.value == null ? '' : String(sel.value);
      for (var i = 0; i < items.length; i++) {
        if (items[i].value === v) return v;
      }
      return null;
    }

    function isSkipped(sel) {
      if (!sel || sel.tagName !== 'SELECT') return true;
      if (sel.multiple) return true;
      if (sel.hasAttribute('data-neural-select-skip')) return true;
      if (sel.closest && sel.closest('.shop-compact')) return true;
      return false;
    }

    function pick(rec, value) {
      var sel = rec.sel;
      if (!sel || rec.dead || sel.disabled) return;
      var match = null;
      var opts = sel.options || [];
      for (var i = 0; i < opts.length; i++) {
        if (String(opts[i].value) === String(value)) { match = opts[i]; break; }
      }
      if (!match) return;
      var matchGroup = match.parentNode && match.parentNode.tagName === 'OPTGROUP'
        ? match.parentNode : null;
      if (match.disabled || (matchGroup && matchGroup.disabled)) return;
      var changed = String(sel.value) !== String(match.value);
      if (changed) {
        sel.value = match.value;
        try { sel.dispatchEvent(new Event('input', { bubbles: true })); } catch (e) {}
        try { sel.dispatchEvent(new Event('change', { bubbles: true })); } catch (e2) {}
      }
      syncContent(rec);
    }

    function syncRootClasses(rec) {
      var sel = rec.sel;
      var rootEl = rec.root;
      var keep = [];
      var list = sel.classList || [];
      for (var i = 0; i < list.length; i++) {
        var cls = list[i];
        if (cls === 'nc-native-select-hidden') continue;
        if (cls.indexOf('nc-') === 0) continue;
        keep.push(cls);
      }
      var next = 'nc-native-select-root nc-select' +
        (keep.length ? (' ' + keep.join(' ')) : '');
      if (rootEl.className !== next) rootEl.className = next;
    }

    function syncRootVisibility(rec) {
      var sel = rec.sel;
      var rootEl = rec.root;
      var hidden = !!sel.hidden;
      try { rootEl.hidden = hidden; } catch (e) {}
      if (sel.style) {
        rootEl.style.maxWidth = sel.style.maxWidth || '';
        rootEl.style.width = sel.style.width || '';
        rootEl.style.minWidth = sel.style.minWidth || '';
        rootEl.style.minHeight = sel.style.minHeight || '';
      }
      var inlineNone = !!(sel.style && sel.style.display === 'none');
      if (inlineNone) rootEl.style.display = 'none';
      else if (!hidden && rootEl.style.display === 'none') rootEl.style.display = '';
    }

    function applyA11y(rec) {
      var sel = rec.sel;
      var trigger = rec.trigger;
      var popup = rec.popup;
      var labelText = rec.lastLabel || 'Выбор значения';
      var target = labelTextTarget(sel, rec.root);
      var labelId = '';
      if (target) {
        if (!target.id) {
          try { target.id = 'nc-select-label-' + (++labelSeq); } catch (e0) {}
        }
        labelId = target.id || '';
      }
      if (trigger) {
        if (labelId && rec.currentEl && rec.currentEl.id) {
          trigger.setAttribute('aria-labelledby', labelId + ' ' + rec.currentEl.id);
          trigger.removeAttribute('aria-label');
        } else {
          trigger.removeAttribute('aria-labelledby');
          trigger.setAttribute('aria-label', labelText);
        }
        if (rec.lastRequired) trigger.setAttribute('aria-required', 'true');
        else trigger.removeAttribute('aria-required');
        if (rec.lastInvalid) trigger.setAttribute('aria-invalid', 'true');
        else trigger.removeAttribute('aria-invalid');
        if (rec.lastDescribed) trigger.setAttribute('aria-describedby', rec.lastDescribed);
        else trigger.removeAttribute('aria-describedby');
      }
      if (popup) {
        if (labelId) {
          popup.setAttribute('aria-labelledby', labelId);
          popup.removeAttribute('aria-label');
        } else {
          popup.removeAttribute('aria-labelledby');
          popup.setAttribute('aria-label', labelText);
        }
      }
    }

    function syncContent(rec) {
      if (!rec || rec.dead) return;
      var sel = rec.sel;
      if (!sel.isConnected) { destroyRecord(rec); return; }
      syncRootClasses(rec);
      syncRootVisibility(rec);
      var items = readItems(sel);
      var key = items.map(function (it) {
        return it.value + '\u0001' + it.label + '\u0001' +
          (it.disabled ? 1 : 0) + '\u0001' + it.group;
      }).join('\u0002');
      var value = activeValue(sel, items);
      var label = deriveLabel(sel);
      var disabled = !!sel.disabled;
      var invalid = sel.getAttribute('aria-invalid') === 'true'
        || (sel.classList && (sel.classList.contains('is-invalid')
          || sel.classList.contains('invalid')
          || sel.classList.contains('error')));
      var required = !!sel.required;
      var described = sel.getAttribute('aria-describedby') || '';
      if (key !== rec.itemsKey || value !== rec.lastValue ||
          label !== rec.lastLabel || disabled !== rec.lastDisabled ||
          invalid !== rec.lastInvalid || required !== rec.lastRequired ||
          described !== rec.lastDescribed) {
        rec.itemsKey = key;
        rec.lastValue = value;
        rec.lastLabel = label;
        rec.lastDisabled = disabled;
        rec.lastInvalid = invalid;
        rec.lastRequired = required;
        rec.lastDescribed = described;
        rec.root.setAttribute('data-disabled', disabled ? '1' : '0');
        rec.root.setAttribute('data-invalid', invalid ? '1' : '0');
        rec.root.setAttribute('data-required', required ? '1' : '0');
        var opts = {
          items: items.map(function (it) {
            return {
              value: it.value, label: it.label,
              disabled: it.disabled, group: it.group
            };
          }),
          value: value,
          label: '',
          ariaLabel: label || 'Выбор значения',
          disabled: disabled,
          placeholder: 'Не выбрано',
          color: '#a9c6ff',
          mode: 'particle',
          particleSize: 3,
          spread: 0.5,
          turbulence: 0.5,
          shade: 0.5,
          speed: 1,
          swatches: false,
          side: 'auto'
        };
        try { rec.instance.setOptions(opts); } catch (e) {}
      }
      applyA11y(rec);
    }

    function syncAllContent() {
      if (destroyed) return;
      Array.from(records.values()).forEach(function (rec) { syncContent(rec); });
    }

    function syncLayout(rec) {
      if (!rec || rec.dead) return;
      if (!rec.sel.isConnected) { destroyRecord(rec); return; }
      syncRootVisibility(rec);
    }

    function syncAllLayout() {
      records.forEach(function (rec) { syncLayout(rec); });
    }

    function scheduleScan() {
      if (scanFrame || destroyed) return;
      scanFrame = requestAnimationFrame(function () {
        scanFrame = 0;
        if (!destroyed) scan();
      });
    }

    function destroyRecord(rec) {
      if (!rec || rec.dead) return;
      rec.dead = true;
      try { if (rec.mo) rec.mo.disconnect(); } catch (e) {}
      try { rec.sel.removeEventListener('change', rec.onNative); } catch (e5) {}
      try { rec.sel.removeEventListener('input', rec.onNative); } catch (e6) {}
      try { delete rec.sel.value; } catch (e7a) {}
      try { delete rec.sel.selectedIndex; } catch (e7b) {}
      unhookOptions(rec.sel);
      try { if (rec.instance) rec.instance.destroy(); } catch (e7) {}
      try { if (rec.root && rec.root.parentNode) rec.root.parentNode.removeChild(rec.root); } catch (e8) {}
      try { rec.sel.classList.remove('nc-native-select-hidden'); } catch (e9) {}
      try {
        if (rec.origAriaHidden == null) rec.sel.removeAttribute('aria-hidden');
        else rec.sel.setAttribute('aria-hidden', rec.origAriaHidden);
      } catch (e10) {}
      try {
        if (rec.origTabindex == null) rec.sel.removeAttribute('tabindex');
        else rec.sel.setAttribute('tabindex', rec.origTabindex);
      } catch (e11) {}
      try { rec.sel.removeAttribute('data-neural-select-enhanced'); } catch (e12) {}
      records.delete(rec.sel);
    }

    function destroyAll() {
      destroyed = true;
      if (scanFrame) cancelAnimationFrame(scanFrame);
      if (resetTimer) clearTimeout(resetTimer);
      document.removeEventListener('click', onDocClickCapture, true);
      document.removeEventListener('reset', onDocReset, true);
      if (globalMO) globalMO.disconnect();
      if (scopeEffect) {
        try { scopeEffect.instance.destroy(); } catch (e0) {}
        try { if (scopeEffect.root.parentNode) scopeEffect.root.parentNode.removeChild(scopeEffect.root); } catch (e00) {}
        scopeEffect = null;
        scopeEffectTrigger = null;
        scopeEffectOpen = false;
      }
      Array.from(records.values()).forEach(destroyRecord);
      selectEnhancer = null;
    }

    function onDocClickCapture(event) {
      var target = event.target;
      if (!target || !target.closest) return;
      if (target.closest('.nc-native-select-root')) return;
      var lab = target.closest('label');
      if (!lab) return;
      var control = null;
      try { control = lab.control; } catch (e0) {}
      if (!control && lab.htmlFor) {
        try { control = document.getElementById(lab.htmlFor); } catch (e1) {}
      }
      if (!control || control.tagName !== 'SELECT') return;
      var rec = records.get(control);
      if (!rec || rec.dead) return;
      event.preventDefault();
      try {
        if (rec.instance && rec.instance.focus) rec.instance.focus();
        else if (rec.trigger) rec.trigger.focus();
      } catch (e2) {}
    }

    function onDocReset() {
      if (destroyed) return;
      if (resetTimer) clearTimeout(resetTimer);
      resetTimer = setTimeout(function () {
        resetTimer = 0;
        syncAllContent();
      }, 0);
      syncAllContent();
    }

    function defineSelectorHooks(rec) {
      var sel = rec.sel;
      try {
        if (valueDesc && valueDesc.get && valueDesc.set) {
          Object.defineProperty(sel, 'value', {
            configurable: true,
            enumerable: false,
            get: function () { return valueDesc.get.call(this); },
            set: function (v) {
              valueDesc.set.call(this, v);
              syncContent(rec);
            }
          });
        }
      } catch (e0) {}
      try {
        if (indexDesc && indexDesc.get && indexDesc.set) {
          Object.defineProperty(sel, 'selectedIndex', {
            configurable: true,
            enumerable: false,
            get: function () { return indexDesc.get.call(this); },
            set: function (v) {
              indexDesc.set.call(this, v);
              syncContent(rec);
            }
          });
        }
      } catch (e1) {}
    }

    function attach(sel) {
      if (isSkipped(sel) || records.has(sel)) return;
      if (sel.hasAttribute('data-neural-select-enhanced')) return;
      if (!sel.parentNode) return;
      var initItems = readItems(sel);
      var initValue = activeValue(sel, initItems);
      var initLabel = deriveLabel(sel);
      var root = document.createElement('div');
      root.className = 'nc-native-select-root nc-select';
      root.setAttribute('data-neural-native-select', '');
      var instance = null;
      var rec = {
        sel: sel, root: root, trigger: null, popup: null, currentEl: null,
        instance: null, dead: false, itemsKey: null, lastValue: '__init__',
        lastLabel: '__init__', lastDisabled: null, lastInvalid: null,
        lastRequired: null, lastDescribed: null, mo: null,
        origAriaHidden: sel.getAttribute('aria-hidden'),
        origTabindex: sel.getAttribute('tabindex')
      };
      var keep = [];
      var list = sel.classList || [];
      for (var ci = 0; ci < list.length; ci++) {
        var cls = list[ci];
        if (cls === 'nc-native-select-hidden' || cls.indexOf('nc-') === 0) continue;
        keep.push(cls);
      }
      root.className = 'nc-native-select-root nc-select' +
        (keep.length ? (' ' + keep.join(' ')) : '');
      sel.parentNode.insertBefore(root, sel.nextSibling);
      try { rec.instance = window.NeuralVendor.createParticleSelect({ root: root }, {
        items: initItems.map(function (it) {
          return {
            value: it.value, label: it.label,
            disabled: it.disabled, group: it.group
          };
        }),
        value: initValue,
        label: '',
        placeholder: 'Не выбрано',
        ariaLabel: initLabel || 'Выбор значения',
        disabled: !!sel.disabled,
        color: '#a9c6ff',
        mode: 'particle',
        particleSize: 3,
        spread: 0.5,
        turbulence: 0.5,
        shade: 0.5,
        speed: 1,
        swatches: false,
        side: 'auto',
        onChange: function (v) { pick(rec, v); }
      }); } catch (err) { rec.instance = null; }
      if (!rec.instance) {
        if (root.parentNode) root.parentNode.removeChild(root);
        records.delete(sel);
        return;
      }
      rec.trigger = root.querySelector('.cui-ps-trigger');
      rec.popup = root.querySelector('.cui-ps-popup');
      rec.currentEl = root.querySelector('[data-current]');
      sel.setAttribute('data-neural-select-enhanced', '1');
      sel.classList.add('nc-native-select-hidden');
      sel.setAttribute('aria-hidden', 'true');
      sel.setAttribute('tabindex', '-1');
      rec.onNative = function () {
        syncContent(rec);
      };
      sel.addEventListener('change', rec.onNative);
      sel.addEventListener('input', rec.onNative);
      root.addEventListener('pointerdown', function () {
        syncContent(rec);
      }, true);
      root.addEventListener('focusin', function () {
        syncContent(rec);
      }, true);
      if (typeof MutationObserver === 'function') {
        rec.mo = new MutationObserver(function () {
          syncContent(rec);
        });
        rec.mo.observe(sel, {
          childList: true, subtree: true, characterData: true,
          attributes: true,
          attributeFilter: ['disabled', 'class', 'aria-label', 'aria-labelledby',
            'aria-describedby', 'aria-invalid', 'required', 'style', 'hidden',
            'title', 'value', 'multiple']
        });
      }
      records.set(sel, rec);
      defineSelectorHooks(rec);
      syncContent(rec);
    }

    function destroyScopeEffect() {
      if (scopeEffect) {
        try { scopeEffect.instance.destroy(); } catch (e) {}
        try { if (scopeEffect.root.parentNode) scopeEffect.root.parentNode.removeChild(scopeEffect.root); } catch (e2) {}
      }
      scopeEffect = null;
      scopeEffectTrigger = null;
      scopeEffectOpen = false;
    }

    function syncScopeEffect() {
      var wrap = null, trig = null;
      try {
        wrap = document.querySelector('.scope-wrap');
        trig = wrap ? wrap.querySelector('.scope-trigger') : null;
      } catch (e) {}
      if (!wrap || !trig) { destroyScopeEffect(); return; }
      if (!scopeEffect || scopeEffectTrigger !== trig || !scopeEffect.root.isConnected) {
        destroyScopeEffect();
        var rootEl = document.createElement('div');
        rootEl.className = 'nc-scope-select-effect nc-select';
        rootEl.setAttribute('aria-hidden', 'true');
        rootEl.setAttribute('data-neural-scope-effect', '');
        wrap.appendChild(rootEl);
        var inst = null;
        try {
          inst = window.NeuralVendor.createParticleSelect({ root: rootEl }, {
            items: [{ value: '0', label: 'Весь бот' }],
            value: '0',
            label: '',
            placeholder: 'Выбор области',
            ariaLabel: 'Выбор контекста',
            disabled: false,
            color: '#a9c6ff',
            mode: 'particle',
            particleSize: 3,
            spread: 0.5,
            turbulence: 0.5,
            shade: 0.5,
            speed: 1,
            swatches: false,
            side: 'auto',
            onChange: function () { /* animation never mutates model */ }
          });
        } catch (e3) { inst = null; }
        if (!inst) {
          if (rootEl.parentNode) rootEl.parentNode.removeChild(rootEl);
          return;
        }
        var pt = rootEl.querySelector('.cui-ps-trigger');
        if (pt) { pt.setAttribute('tabindex', '-1'); pt.setAttribute('aria-hidden', 'true'); }
        scopeEffect = { root: rootEl, instance: inst };
        scopeEffectTrigger = trig;
      }
      scopeEffect.root.style.left = Math.round(trig.offsetLeft) + 'px';
      scopeEffect.root.style.top = Math.round(trig.offsetTop) + 'px';
      scopeEffect.root.style.width = Math.max(1, Math.round(trig.offsetWidth)) + 'px';
      scopeEffect.root.style.height = Math.max(1, Math.round(trig.offsetHeight)) + 'px';
      var panel = null;
      try { panel = document.querySelector('#scope-panel'); } catch (e4) {}
      var shell = null;
      try { shell = document.querySelector('.app-shell'); } catch (e7) {}
      var staticMode = !!shell && (shell.getAttribute('data-quality') === 'off' ||
        shell.getAttribute('data-reduced') === '1');
      if (staticMode) {
        if (scopeEffectOpen) {
          try { scopeEffect.instance.close(); } catch (e8) {}
          scopeEffectOpen = false;
        }
        return;
      }
      if (panel && !scopeEffectOpen) {
        var items = [];
        var opts = panel.querySelectorAll('.scope-option');
        for (var i = 0; i < opts.length; i++) {
          var titleEl = opts[i].querySelector('.scope-option__title');
          var label = String((titleEl && titleEl.textContent) ||
            opts[i].getAttribute('title') || opts[i].textContent || '')
            .replace(/\s+/g, ' ').trim().slice(0, 80);
          if (label) items.push({ value: String(i), label: label });
        }
        if (!items.length) return;
        try {
          scopeEffect.instance.setOptions({ items: items, value: '0', disabled: false });
          scopeEffect.instance.open();
          scopeEffectOpen = true;
        } catch (e5) {}
      } else if (!panel && scopeEffectOpen) {
        try { scopeEffect.instance.close(); } catch (e6) {}
        scopeEffectOpen = false;
      }
    }

    function scan() {
      if (destroyed) return;
      records.forEach(function (rec) {
        if (!rec.sel.isConnected) destroyRecord(rec);
      });
      var list = [];
      try {
        list = document.querySelectorAll('select');
      } catch (e) { list = []; }
      for (var i = 0; i < list.length; i++) attach(list[i]);
      syncScopeEffect();
    }

    var globalMO = new MutationObserver(function (mutations) {
      var needScan = false;
      for (var i = 0; i < mutations.length; i++) {
        var m = mutations[i];
        if (m.type === 'childList') { needScan = true; break; }
        if (m.type === 'attributes') {
          var an = m.attributeName;
          if (an === 'data-quality' || an === 'data-reduced') { needScan = true; break; }
        }
      }
      if (needScan) scheduleScan();
    });
    try {
      globalMO.observe(document.body, {
        childList: true, subtree: true,
        attributes: true,
        attributeFilter: ['class', 'hidden', 'data-quality', 'data-reduced']
      });
    } catch (e) {}

    document.addEventListener('click', onDocClickCapture, true);
    document.addEventListener('reset', onDocReset, true);
    selectEnhancer = {
      scan: scan,
      destroy: destroyAll,
      records: records,
      syncAll: syncAllContent
    };
    scan();
    return selectEnhancer;
  }

  root.__NeuralConsole = {
    frame: NeuralFrame,
    select: NeuralSelect,
    ascii: NeuralAscii,
    enhanceSelects: enhanceSelects
  };
})(typeof window === 'undefined' ? globalThis : window);
