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
  function notifySelectOpen(open, hostEl) {
    try {
      if (root.NeuralScene && root.NeuralScene.current &&
          typeof root.NeuralScene.current.setSelectOpen === 'function') {
        root.NeuralScene.current.setSelectOpen(!!open, hostEl || null);
      }
    } catch (e) {}
  }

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
    mounted: function () {
      var self = this;
      this._onVendorReady = function () {
        if (!self.instance) self.mountOriginal();
      };
      if (root.addEventListener) {
        root.addEventListener('neural-modules-ready', this._onVendorReady);
      }
      this.mountOriginal();
    },
    beforeUnmount: function () {
      if (root.removeEventListener && this._onVendorReady) {
        root.removeEventListener('neural-modules-ready', this._onVendorReady);
      }
      this.destroyOriginal();
    },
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
              onChange: function (v) { self.chooseValue(v); },
              onOpenChange: function (open) { notifySelectOpen(open, self.$refs.root); }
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
  function asciiStaticMode() {
    try {
      var shell = document.querySelector && document.querySelector('.app-shell');
      if (shell && (shell.getAttribute('data-quality') === 'off' ||
          shell.getAttribute('data-reduced') === '1')) return true;
      var de = document.documentElement;
      if (de && de.getAttribute('data-reduced') === '1') return true;
      if (root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches) return true;
    } catch (e) {}
    return false;
  }
  function trimOuterBlank(text) {
    var lines = String(text == null ? '' : text).split('\n');
    var a = 0, b = lines.length;
    while (a < b && !/\S/.test(lines[a])) a++;
    while (b > a && !/\S/.test(lines[b - 1])) b--;
    return lines.slice(a, b).join('\n');
  }
  var NeuralAscii = {
    name: 'NeuralAscii',
    props: {
      recipe: { type: String, required: true },
      options: { type: Object, default: function () { return {}; } },
      fps: { type: Number, default: 0 },
      label: { type: String, default: '' },
      decorative: { type: Boolean, default: false },
      once: { type: Boolean, default: false },
      duration: { type: Number, default: 1600 },
      trim: { type: Boolean, default: false },
      fit: { type: Boolean, default: false }
    },
    template: [
      '<pre class="nc-ascii nc-ascii-recipe" role="img"',
      '     :aria-label="decorative ? null : (label || recipe)"',
      '     :aria-hidden="decorative ? \'true\' : null" ref="el"></pre>'
    ].join('\n'),
    mounted: function () {
      this._onQuality = function () {
        // Only a transition to/from static mode needs an ASCII rerender.
        // Full<->light quality adaptation must not restart one-shot recipes
        // (e.g. the Status checked-at scramble), shift card height mid-scroll
        // or invalidate a prepared scroll raster.
        var st = asciiStaticMode();
        if (this._lastAsciiStatic === st) return;
        this.renderRecipe();
      }.bind(this);
      if (root.addEventListener) root.addEventListener('neural-system-mode-change', this._onQuality);
      this._setupFit();
      this.renderRecipe();
    },
    beforeUnmount: function () {
      if (root.removeEventListener) root.removeEventListener('neural-system-mode-change', this._onQuality);
      this._teardownFit();
      this.cleanup();
    },
    watch: {
      recipe: function () { this.renderRecipe(); },
      options: { deep: true, handler: function () { this.renderRecipe(); } },
      fps: function () { this.renderRecipe(); },
      fit: function () { this._setupFit(); this.renderRecipe(); }
    },
    methods: {
      _measureFitCols: function (el) {
        var w = 0, fs = 12;
        try {
          var host = (el && el.parentElement) || el;
          w = (host && host.clientWidth) || 0;
          if (host && host !== el && root.getComputedStyle) {
            // Available content width, not border-box: padded hosts such as
            // .nc-map-skeleton must not overflow their own inner area.
            var hcs = root.getComputedStyle(host);
            var pl = parseFloat(hcs.paddingLeft) || 0;
            var pr = parseFloat(hcs.paddingRight) || 0;
            w = Math.max(0, w - pl - pr);
          }
          if (!w) w = (el && el.clientWidth) || 0;
          if (el && root.getComputedStyle) fs = parseFloat(root.getComputedStyle(el).fontSize) || 12;
        } catch (e) { w = 0; }
        if (!w) return 0;
        // Leave a 2px safety margin for font metrics/subpixel rounding so the
        // pre never reports scrollWidth > clientWidth at 245/308/238px hosts.
        return Math.max(24, Math.min(64, Math.floor((w - 2) / Math.max(4, fs * 0.61))));
      },
      _setupFit: function () {
        if (!this.fit) return;
        var el = this.$refs.el;
        this._fitCols = this._measureFitCols(el);
        if (typeof ResizeObserver === 'function' && el) {
          var self = this;
          if (this._fitObserver) { try { this._fitObserver.disconnect(); } catch (e0) {} }
          this._fitObserver = new ResizeObserver(function () {
            var c = self._measureFitCols(self.$refs.el);
            if (c && c !== self._fitCols) {
              self._fitCols = c;
              self.renderRecipe();
            }
          });
          try { this._fitObserver.observe(el.parentElement || el); } catch (e1) {}
        }
      },
      _teardownFit: function () {
        if (this._fitObserver) {
          try { this._fitObserver.disconnect(); } catch (e0) {}
          this._fitObserver = null;
        }
      },
      cleanup: function () {
        if (this._onceTimer) { clearTimeout(this._onceTimer); this._onceTimer = null; }
        if (this._cleanup) {
          try { this._cleanup(); } catch (e) {}
          this._cleanup = null;
        }
        this._handle = null;
        this._handleRecipe = null;
        this._handleFps = null;
      },
      renderRecipe: function () {
        var el = this.$refs.el;
        if (!el || !window.NeuralASCII) { this.cleanup(); return; }
        var baseOpts = this.options || {};
        var opts = baseOpts;
        if (this.fit) {
          if (!this._fitCols) this._fitCols = this._measureFitCols(el);
          if (this._fitCols) opts = Object.assign({}, baseOpts, { cols: this._fitCols });
        }
        var staticMode = asciiStaticMode();
        this._lastAsciiStatic = staticMode;
        if (this.once) {
          this.cleanup();
          var self = this;
          if (staticMode) {
            var st = window.NeuralASCII.frameText(this.recipe, 0, opts);
            el.textContent = this.trim ? trimOuterBlank(st) : (st || '');
            return;
          }
          if (window.NeuralASCII.mount) {
            this._cleanup = window.NeuralASCII.mount(
              el, this.recipe, opts, { fps: 20 }
            );
            this._onceTimer = setTimeout(function () {
              self._onceTimer = null;
              if (self._cleanup) {
                try { self._cleanup(); } catch (e) {}
                self._cleanup = null;
              }
              var fin = window.NeuralASCII.frameText(self.recipe, 0, opts);
              el.textContent = self.trim ? trimOuterBlank(fin) : (fin || '');
            }, Math.max(300, this.duration));
          } else {
            var txt = window.NeuralASCII.frameText(this.recipe, 0, opts);
            el.textContent = this.trim ? trimOuterBlank(txt) : (txt || '');
          }
          return;
        }
        if (this.fps > 0 && !staticMode && window.NeuralASCII.mount) {
          // Preserve the live coordinator handle and animation phase across
          // options/data updates; only recipe/fps changes remount.
          if (this._handle && this._handle.update &&
              this._handleRecipe === this.recipe && this._handleFps === this.fps) {
            this._handle.update(opts);
            return;
          }
          this.cleanup();
          this._handle = window.NeuralASCII.mount(
            el, this.recipe, opts, { fps: this.fps }
          );
          this._handleRecipe = this.recipe;
          this._handleFps = this.fps;
          this._cleanup = this._handle;
          return;
        }
        this.cleanup();
        var text = window.NeuralASCII.frameText(
          this.recipe, 0, opts
        );
        if (!text && window.NeuralASCII.mount) {
          // Static frame via original mount at fps=0 (handles still frames).
          this._cleanup = window.NeuralASCII.mount(el, this.recipe, opts, { fps: 0 });
          return;
        }
        el.textContent = this.trim ? trimOuterBlank(text) : (text || '');
      }
    }
  };

  // ── choice registry: one owner per native/control surface ───────────────
  // Shared with the renderer so every select/choice group is discoverable,
  // including non-standard widgets marked with data-fx-choice in templates.
  var CHOICES = [
    'select', '[role="combobox"]', '[role="listbox"]',
    '[aria-haspopup="listbox"]', '[role="radiogroup"]', '[role="tablist"]',
    '.module-filters', '.model-tasks__filter', '.shop-mode-picker',
    '[data-fx-choice]'
  ].join(',');
  function choiceCandidates(root) {
    if (!root || typeof root.querySelectorAll !== 'function') return [];
    var found = Array.from(root.querySelectorAll(CHOICES));
    if (root.nodeType === 1 && root.matches && root.matches(CHOICES)) {
      found.unshift(root);
    }
    return found.filter(function (el) {
      try {
        return !el.closest ||
          !el.closest('.nc-scope-select-effect,.nc-native-select-root,.cui-ps,[data-fx-portal]');
      } catch (e) { return true; }
    });
  }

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
    var choiceOwners = new Map();
    var listAdapters = new Map();
    var staticChoices = new Map();
    var destroyed = false;
    var scanFrame = 0;
    var resetTimer = 0;
    var scopeEffect = null;
    var scopeEffectOpen = false;
    var scopeEffectTrigger = null;
    var scopeRouteHandler = null;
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
      // All native select controls participate: single, multiple, size>1,
      // optgroup, disabled/empty. `.shop-compact` and the legacy skip marker
      // are not justified exceptions (spec §4.3).
      if (!sel || sel.tagName !== 'SELECT') return true;
      return false;
    }

    function isSelectVisible(sel) {
      if (!sel || !sel.isConnected) return false;
      if (sel.hidden) return false;
      if (sel.style && sel.style.display === 'none') return false;
      try {
        if (sel.closest) {
          var hiddenAncestor = sel.closest('[hidden]');
          if (hiddenAncestor) return false;
        }
        if (typeof sel.getClientRects === 'function') {
          var rects = sel.getClientRects();
          if (rects && rects.length) {
            return rects[0].width > 0 && rects[0].height > 0;
          }
          // Real browser layout exists for connected elements; zero rects
          // mean an ancestor (v-show/modal/drawer) hides the control.
          if (typeof document !== 'undefined' && document.body &&
              typeof document.body.getClientRects === 'function') return false;
        }
      } catch (e) {}
      return true;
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
      if (!rec || !rec.root) return;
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
      if (rec.multi) { syncMultiContent(rec); return; }
      var sel = rec.sel;
      if (!sel.isConnected) { destroyRecord(rec); return; }
      if (!rec.instance) {
        if (!isSelectVisible(sel)) return;
        initSingleInstance(rec);
        if (!rec.instance) return;
      }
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
      if (rec.multi) { syncMultiContent(rec); return; }
      if (!rec.instance && isSelectVisible(rec.sel)) syncContent(rec);
      else syncRootVisibility(rec);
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
      try { rec.sel.removeEventListener('keydown', rec.onMultiKey); } catch (e6k) {}
      try { rec.sel.removeEventListener('pointerdown', rec.onMultiPointer); } catch (e6p) {}
      try { delete rec.sel.value; } catch (e7a) {}
      try { delete rec.sel.selectedIndex; } catch (e7b) {}
      unhookOptions(rec.sel);
      try { if (rec.instance) rec.instance.destroy(); } catch (e7) {}
      try { if (rec.effect) destroyFxLayer(rec.effect); } catch (e7e) {}
      try { if (rec.root && rec.root.parentNode) rec.root.parentNode.removeChild(rec.root); } catch (e8) {}
      try { rec.sel.classList.remove('nc-native-select-hidden'); } catch (e9) {}
      try { rec.sel.classList.remove('nc-native-select-multi'); } catch (e9m) {}
      try {
        if (rec.origAriaHidden == null) rec.sel.removeAttribute('aria-hidden');
        else rec.sel.setAttribute('aria-hidden', rec.origAriaHidden);
      } catch (e10) {}
      try {
        if (rec.origTabindex == null) rec.sel.removeAttribute('tabindex');
        else rec.sel.setAttribute('tabindex', rec.origTabindex);
      } catch (e11) {}
      try { rec.sel.removeAttribute('data-neural-select-enhanced'); } catch (e12) {}
      try { rec.sel.removeAttribute('data-neural-select-multi'); } catch (e13) {}
      records.delete(rec.sel);
      choiceOwners.delete(rec.sel);
    }

    function destroyAll() {
      destroyed = true;
      if (scanFrame) cancelAnimationFrame(scanFrame);
      if (resetTimer) clearTimeout(resetTimer);
      document.removeEventListener('click', onDocClickCapture, true);
      document.removeEventListener('reset', onDocReset, true);
      if (globalMO) globalMO.disconnect();
      if (scopeRouteHandler) {
        try { window.removeEventListener('hashchange', scopeRouteHandler); } catch (e0a) {}
        try { window.removeEventListener('popstate', scopeRouteHandler); } catch (e0b) {}
        scopeRouteHandler = null;
      }
      destroyScopeEffect();
      destroyAllChoices();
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

    function initSingleInstance(rec) {
      if (!rec || rec.dead || rec.multi || rec.instance) return;
      var sel = rec.sel;
      if (!sel || !sel.isConnected || !sel.parentNode || !isSelectVisible(sel)) return;
      if (sel.hasAttribute('data-neural-select-enhanced')) return;
      var initItems = readItems(sel);
      var initValue = activeValue(sel, initItems);
      var initLabel = deriveLabel(sel);
      var root = document.createElement('div');
      root.className = 'nc-native-select-root nc-select';
      root.setAttribute('data-neural-native-select', '');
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
      rec.root = root;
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
        onChange: function (v) { pick(rec, v); },
        onOpenChange: notifySelectOpen
      }); } catch (err) { rec.instance = null; }
      if (!rec.instance) {
        if (root.parentNode) root.parentNode.removeChild(root);
        rec.root = null;
        return;
      }
      rec.trigger = root.querySelector('.cui-ps-trigger');
      rec.popup = root.querySelector('.cui-ps-popup');
      rec.currentEl = root.querySelector('[data-current]');
      sel.setAttribute('data-neural-select-enhanced', '1');
      sel.classList.add('nc-native-select-hidden');
      sel.setAttribute('aria-hidden', 'true');
      sel.setAttribute('tabindex', '-1');
      root.addEventListener('pointerdown', function () {
        syncContent(rec);
      }, true);
      root.addEventListener('focusin', function () {
        syncContent(rec);
      }, true);
      syncContent(rec);
    }

    function attach(sel) {
      if (isSkipped(sel) || records.has(sel)) return;
      if (sel.hasAttribute('data-neural-select-enhanced')) return;
      if (!sel.parentNode) return;
      if (sel.multiple || (sel.size && sel.size > 1)) {
        attachMulti(sel);
        return;
      }
      var rec = {
        sel: sel, root: null, trigger: null, popup: null, currentEl: null,
        instance: null, dead: false, multi: false, itemsKey: null, lastValue: '__init__',
        lastLabel: '__init__', lastDisabled: null, lastInvalid: null,
        lastRequired: null, lastDescribed: null, mo: null,
        origAriaHidden: sel.getAttribute('aria-hidden'),
        origTabindex: sel.getAttribute('tabindex')
      };
      rec.onNative = function () {
        syncContent(rec);
      };
      sel.addEventListener('change', rec.onNative);
      sel.addEventListener('input', rec.onNative);
      if (typeof MutationObserver === 'function') {
        rec.mo = new MutationObserver(function () {
          syncContent(rec);
        });
        rec.mo.observe(sel, {
          childList: true, subtree: true, characterData: true,
          attributes: true,
          attributeFilter: ['disabled', 'class', 'aria-label', 'aria-labelledby',
            'aria-describedby', 'aria-invalid', 'required', 'style', 'hidden',
            'title', 'value', 'multiple', 'label']
        });
      }
      records.set(sel, rec);
      defineSelectorHooks(rec);
      syncContent(rec);
    }

    // ── multiple / size>1: keep the native control fully functional ────────
    // No single-value pick(): selected ranges/values, keyboard and native
    // <select> semantics stay on the original element; a lazy passive layer
    // only reacts to a real user change with a local particle impulse.
    function attachMulti(sel) {
      if (records.has(sel) || sel.hasAttribute('data-neural-select-enhanced')) return;
      var rec = {
        sel: sel, root: null, trigger: null, popup: null, currentEl: null,
        instance: null, effect: null, dead: false, multi: true,
        itemsKey: null, lastValue: '__init__', lastLabel: '', lastDisabled: null,
        lastInvalid: null, lastRequired: null, lastDescribed: null, mo: null,
        origAriaHidden: sel.getAttribute('aria-hidden'),
        origTabindex: sel.getAttribute('tabindex')
      };
      sel.setAttribute('data-neural-select-enhanced', '1');
      sel.setAttribute('data-neural-select-multi', '1');
      sel.classList.add('nc-native-select-multi');
      rec.onNative = function () {
        syncMultiContent(rec);
        pulseMulti(rec);
      };
      rec.onMultiKey = function (ev) {
        if (ev && (ev.key === 'ArrowUp' || ev.key === 'ArrowDown' ||
            ev.key === 'Home' || ev.key === 'End' || ev.key === ' ')) {
          rec.multiInput = true;
        }
      };
      rec.onMultiPointer = function () { rec.multiInput = true; };
      sel.addEventListener('change', rec.onNative);
      sel.addEventListener('input', rec.onNative);
      sel.addEventListener('keydown', rec.onMultiKey, { passive: true });
      sel.addEventListener('pointerdown', rec.onMultiPointer, { passive: true });
      if (typeof MutationObserver === 'function') {
        rec.mo = new MutationObserver(function () { syncMultiContent(rec); });
        rec.mo.observe(sel, {
          childList: true, subtree: true, characterData: true,
          attributes: true,
          attributeFilter: ['disabled', 'class', 'style', 'hidden', 'title',
            'multiple', 'size', 'label']
        });
      }
      records.set(sel, rec);
    }

    function multiItemsKey(sel) {
      var items = readItems(sel);
      return items.map(function (it) {
        return it.value + '\u0001' + it.label + '\u0001' +
          (it.disabled ? 1 : 0) + '\u0001' + it.group;
      }).join('\u0002');
    }

    function syncMultiContent(rec) {
      if (!rec || rec.dead) return;
      if (!rec.sel.isConnected) { destroyRecord(rec); return; }
      var key = multiItemsKey(rec.sel);
      if (key !== rec.itemsKey) rec.itemsKey = key;
      if (rec.effect && (!isSelectVisible(rec.sel) || rec.sel.disabled)) {
        destroyFxLayer(rec.effect);
        rec.effect = null;
      }
    }

    function pulseMulti(rec) {
      if (!rec || rec.dead || rec.sel.disabled) return;
      if (scopeStaticMode() || !isSelectVisible(rec.sel)) return;
      var sel = rec.sel;
      var items = readItems(sel);
      if (!items.length) return;
      var rect = sel.getBoundingClientRect();
      if (!(rect.width > 1 && rect.height > 1)) return;
      if (!rec.effect) {
        rec.effect = createFxLayer({
          kind: 'choice',
          host: sel,
          rect: rect,
          items: items,
          value: activeValue(sel, items),
          onOpenChange: null
        });
        if (!rec.effect) return;
      } else {
        moveFxLayer(rec.effect, rect);
        var value = activeValue(sel, items);
        rec.effect.instance.setOptions({
          items: items.map(function (it) {
            return { value: it.value, label: it.label, disabled: it.disabled, group: it.group };
          }),
          value: value
        });
        rec.effect.value = value;
      }
      try {
        rec.effect.instance.setFocusRect({ x: 0, y: 0, w: rect.width, h: rect.height });
        rec.effect.instance.pulse();
      } catch (ePulse) {}
    }

    function scopeRequestFrame(fn) {
      try {
        if (typeof root.requestAnimationFrame === 'function') {
          return root.requestAnimationFrame(fn);
        }
      } catch (e0) {}
      return setTimeout(fn, 16);
    }

    function scopeCancelFrame(id) {
      if (!id) return;
      try {
        if (typeof root.cancelAnimationFrame === 'function') {
          root.cancelAnimationFrame(id);
          return;
        }
      } catch (e0) {}
      try { clearTimeout(id); } catch (e1) {}
    }

    function scopeStaticMode() {
      try {
        var shell = document.querySelector('.app-shell');
        if (shell && (shell.getAttribute('data-quality') === 'off' ||
            shell.getAttribute('data-reduced') === '1')) return true;
        if (root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches) {
          return true;
        }
      } catch (e) {}
      return false;
    }

    function removeScopeWatchers(eff) {
      if (!eff) return;
      if (eff.syncRaf) { scopeCancelFrame(eff.syncRaf); eff.syncRaf = 0; }
      if (eff.followRaf) { scopeCancelFrame(eff.followRaf); eff.followRaf = 0; }
      if (eff.closeCheckRaf) { scopeCancelFrame(eff.closeCheckRaf); eff.closeCheckRaf = 0; }
      if (eff.closeTimer) { clearTimeout(eff.closeTimer); eff.closeTimer = 0; }
      if (eff.mo) { try { eff.mo.disconnect(); } catch (e1) {} eff.mo = null; }
      if (eff.ro) { try { eff.ro.disconnect(); } catch (e2) {} eff.ro = null; }
      if (eff.panel && eff.onPanelScroll) {
        try { eff.panel.removeEventListener('scroll', eff.onPanelScroll); } catch (e3) {}
      }
      if (eff.panel && eff.onPanelPointerMove) {
        try { eff.panel.removeEventListener('pointermove', eff.onPanelPointerMove); } catch (e3b) {}
      }
      if (eff.panel && eff.onPanelPointerDown) {
        try { eff.panel.removeEventListener('pointerdown', eff.onPanelPointerDown, true); } catch (e3bp) {}
      }
      if (eff.panel && eff.onPanelPointerLeave) {
        try { eff.panel.removeEventListener('pointerleave', eff.onPanelPointerLeave); } catch (e3c) {}
      }
      if (eff.panel && eff.onPanelKeyDown) {
        try { eff.panel.removeEventListener('keydown', eff.onPanelKeyDown); } catch (e3k) {}
      }
      if (eff.panel && eff.onPanelInput) {
        try { eff.panel.removeEventListener('input', eff.onPanelInput); } catch (e3i) {}
      }
      if (eff.onAnyScroll) {
        try { document.removeEventListener('scroll', eff.onAnyScroll, true); } catch (e3d) {}
        try { window.removeEventListener('scroll', eff.onAnyScroll); } catch (e3e) {}
        eff.onAnyScroll = null;
      }
      if (eff.onViewport) {
        try { window.removeEventListener('resize', eff.onViewport); } catch (e4) {}
        try { window.removeEventListener('orientationchange', eff.onViewport); } catch (e5) {}
        try {
          if (window.visualViewport && window.visualViewport.removeEventListener) {
            window.visualViewport.removeEventListener('resize', eff.onViewport);
            window.visualViewport.removeEventListener('scroll', eff.onViewport);
          }
        } catch (e6) {}
        eff.onViewport = null;
      }
    }

    function destroyScopeEffect() {
      if (scopeEffect) {
        removeScopeWatchers(scopeEffect);
        try { scopeEffect.instance.destroy(); } catch (e) {}
        try {
          if (scopeEffect.root.parentNode) scopeEffect.root.parentNode.removeChild(scopeEffect.root);
        } catch (e2) {}
      }
      scopeEffect = null;
      scopeEffectTrigger = null;
      scopeEffectOpen = false;
    }

    function detachScopePanel(eff) {
      if (!eff) return;
      if (eff.mo) { try { eff.mo.disconnect(); } catch (e1) {} eff.mo = null; }
      if (eff.ro) { try { eff.ro.disconnect(); } catch (e2) {} eff.ro = null; }
      if (eff.panel) {
        if (eff.onPanelScroll) {
          try { eff.panel.removeEventListener('scroll', eff.onPanelScroll); } catch (e3) {}
        }
        if (eff.onPanelPointerMove) {
          try { eff.panel.removeEventListener('pointermove', eff.onPanelPointerMove); } catch (e3b) {}
        }
        if (eff.onPanelPointerDown) {
          try { eff.panel.removeEventListener('pointerdown', eff.onPanelPointerDown, true); } catch (e3bp) {}
        }
        if (eff.onPanelPointerLeave) {
          try { eff.panel.removeEventListener('pointerleave', eff.onPanelPointerLeave); } catch (e3c) {}
        }
        if (eff.onPanelKeyDown) {
          try { eff.panel.removeEventListener('keydown', eff.onPanelKeyDown); } catch (e3k) {}
        }
        if (eff.onPanelInput) {
          try { eff.panel.removeEventListener('input', eff.onPanelInput); } catch (e3i) {}
        }
      }
      eff.panel = null;
    }

    function scheduleScopeSync(eff) {
      if (!eff || eff !== scopeEffect || eff.syncRaf) return;
      eff.syncRaf = scopeRequestFrame(function () {
        eff.syncRaf = 0;
        if (scopeEffect !== eff) return;
        var panel = eff.panel;
        if (!panel || !panel.isConnected) { syncScopeEffect(); return; }
        syncScopePanel(eff, panel);
      });
    }

    function attachScopeWatchers(eff, panel) {
      detachScopePanel(eff);
      eff.panel = panel;
      eff.readyFrames = 0;
      eff.layoutKey = null;
      eff.styleKey = null;
      eff.focusKey = '';
      eff.activeHoverKey = null;
      eff.activeRowKey = null;
      eff.opening = false;
      eff.pendingFocus = null;
      eff.inputPending = false;
      eff.onPanelScroll = function () { scheduleScopeSync(eff); };
      try { panel.addEventListener('scroll', eff.onPanelScroll, { passive: true }); } catch (e0) {}
      function scopeRowKeyFromTarget(target) {
        var o = null;
        try {
          if (target && target.closest) o = target.closest('.scope-option');
        } catch (eP) { o = null; }
        if (!o) return null;
        var key = o.getAttribute('data-scope-key');
        if (key == null || key === '') {
          try {
            var all = panel.querySelectorAll('.scope-option');
            for (var oi = 0; oi < all.length; oi++) {
              if (all[oi] === o) { key = '__row_' + oi; break; }
            }
          } catch (eP2) {}
        }
        return key;
      }
      eff.onPanelPointerMove = function (ev) {
        var key = scopeRowKeyFromTarget(ev && ev.target);
        if (key !== eff.activeHoverKey) {
          eff.activeHoverKey = key;
          eff.inputPending = key != null;
          scheduleScopeSync(eff);
        }
      };
      eff.onPanelPointerDown = function (ev) {
        var key = scopeRowKeyFromTarget(ev && ev.target);
        if (key != null) {
          eff.activeHoverKey = key;
          eff.inputPending = true;
          scheduleScopeSync(eff);
        }
      };
      eff.onPanelPointerLeave = function () {
        if (eff.activeHoverKey != null) {
          eff.activeHoverKey = null;
          eff.inputPending = false;
          scheduleScopeSync(eff);
        }
      };
      eff.onPanelKeyDown = function (ev) {
        var k = ev && ev.key;
        if (k === 'ArrowDown' || k === 'ArrowUp' || k === 'Home' || k === 'End') {
          if (eff.activeHoverKey != null) eff.activeHoverKey = null;
          eff.inputPending = true;
          scheduleScopeSync(eff);
        } else if (k === 'Enter' && eff.activeHoverKey != null) {
          eff.activeHoverKey = null;
          scheduleScopeSync(eff);
        }
      };
      eff.onPanelInput = function () {
        // Filtering/clearing changes the visible row set: stale pointer hover
        // must not outlive the typed query and steal the selected row.
        if (eff.activeHoverKey != null) eff.activeHoverKey = null;
        eff.inputPending = false;
        scheduleScopeSync(eff);
      };
      try { panel.addEventListener('pointermove', eff.onPanelPointerMove, { passive: true }); } catch (ePm) {}
      try { panel.addEventListener('pointerdown', eff.onPanelPointerDown, { capture: true, passive: true }); } catch (ePdown) {}
      try { panel.addEventListener('pointerleave', eff.onPanelPointerLeave, { passive: true }); } catch (ePl) {}
      try { panel.addEventListener('keydown', eff.onPanelKeyDown, { passive: true }); } catch (eKd) {}
      try { panel.addEventListener('input', eff.onPanelInput, { passive: true }); } catch (eIn) {}
      if (typeof MutationObserver === 'function') {
        eff.mo = new MutationObserver(function () { scheduleScopeSync(eff); });
        try {
          eff.mo.observe(panel, {
            childList: true, subtree: true, characterData: true,
            attributes: true,
            attributeFilter: ['class', 'style', 'data-placement',
              'aria-selected', 'data-scope-active-key']
          });
        } catch (e1) {}
      }
      if (typeof ResizeObserver === 'function') {
        eff.ro = new ResizeObserver(function () { scheduleScopeSync(eff); });
        try { eff.ro.observe(panel); } catch (e2) {}
        try { if (eff.wrap) eff.ro.observe(eff.wrap); } catch (e2b) {}
        try { if (eff.trig) eff.ro.observe(eff.trig); } catch (e2c) {}
      }
      if (!eff.onViewport) {
        eff.onViewport = function () { scheduleScopeSync(eff); };
        try { window.addEventListener('resize', eff.onViewport, { passive: true }); } catch (e3) {}
        try { window.addEventListener('orientationchange', eff.onViewport, { passive: true }); } catch (e4) {}
        try {
          if (window.visualViewport && window.visualViewport.addEventListener) {
            window.visualViewport.addEventListener('resize', eff.onViewport, { passive: true });
            window.visualViewport.addEventListener('scroll', eff.onViewport, { passive: true });
          }
        } catch (e5) {}
      }
      if (!eff.onAnyScroll) {
        eff.onAnyScroll = function () { scheduleScopeSync(eff); };
        try { document.addEventListener('scroll', eff.onAnyScroll, { capture: true, passive: true }); } catch (eS1) {}
        try { window.addEventListener('scroll', eff.onAnyScroll, { passive: true }); } catch (eS2) {}
      }
    }

    function createScopeEffect(wrap, trig, panel) {
      var rootEl = document.createElement('div');
      rootEl.className = 'nc-scope-select-effect nc-select';
      rootEl.setAttribute('aria-hidden', 'true');
      rootEl.setAttribute('inert', '');
      rootEl.setAttribute('data-neural-scope-effect', '');
      rootEl.setAttribute('data-fx-portal', '');
      // Portal outside the reflowing header wrap: fixed viewport coordinates
      // keep opening/closing geometry independent of trigger label width.
      var portal = document.body || wrap;
      portal.appendChild(rootEl);
      var inst = null;
      try {
        inst = window.NeuralVendor.createParticleSelect({ root: rootEl }, {
          items: [],
          value: null,
          label: '',
          placeholder: '',
          ariaLabel: '',
          disabled: false,
          color: '#a9c6ff',
          mode: 'particle',
          particleSize: 3,
          spread: 0.5,
          turbulence: 0.5,
          shade: 0.5,
          speed: 1,
          swatches: false,
          side: 'bottom',
          overlay: true,
          passive: true,
          onChange: function () { /* animation never mutates model */ },
          onOpenChange: notifySelectOpen,
          onOpenComplete: function () {
            if (scopeEffect && scopeEffect.instance === inst) {
              onScopeOpenComplete(scopeEffect, scopeEffect.openGen);
            }
          }
        });
      } catch (e3) { inst = null; }
      if (!inst) {
        if (rootEl.parentNode) rootEl.parentNode.removeChild(rootEl);
        return null;
      }
      var eff = {
        root: rootEl, instance: inst, wrap: wrap, trig: trig, panel: panel,
        popup: rootEl.querySelector('.cui-ps-popup'),
        trigger: rootEl.querySelector('.cui-ps-trigger'),
        open: false, closing: false, ready: false, opening: false,
        openGen: 0, pendingFocus: null, inputPending: false, openingAreaKey: '',
        itemsKey: null, valueKey: '__none__', layoutKey: null, styleKey: null,
        geomKey: '', focusKey: '', activeHoverKey: null, activeRowKey: null,
        syncRaf: 0, followRaf: 0, closeCheckRaf: 0, closeTimer: 0, followUntil: 0,
        readyFrames: 0, mo: null, ro: null, onPanelScroll: null,
        onPanelPointerMove: null, onPanelPointerDown: null,
        onPanelPointerLeave: null, onPanelKeyDown: null, onPanelInput: null,
        onAnyScroll: null, onViewport: null
      };
      if (eff.trigger) {
        eff.trigger.setAttribute('tabindex', '-1');
        eff.trigger.setAttribute('aria-hidden', 'true');
        eff.trigger.removeAttribute('role');
        eff.trigger.removeAttribute('aria-haspopup');
      }
      if (eff.popup) {
        eff.popup.setAttribute('aria-hidden', 'true');
        eff.popup.removeAttribute('role');
        eff.popup.setAttribute('tabindex', '-1');
      }
      return eff;
    }

    function copyScopePopupStyle(eff, panel) {
      // Surface-only mode: the real menu owns its opaque frame/background and
      // all text; the decorative Particle Select layer must not draw a second
      // frame/backdrop or duplicate text.
      var pop = eff.popup;
      if (!pop) return '';
      if (eff.styleKey !== 'surface-only') {
        eff.styleKey = 'surface-only';
        pop.style.background = 'transparent';
        pop.style.backgroundColor = 'transparent';
        pop.style.backgroundImage = 'none';
        pop.style.border = '0';
        pop.style.boxShadow = 'none';
        pop.style.color = 'transparent';
      }
      return 'surface-only';
    }

    function scopePanelSnapshot(panel) {
      var rect = panel.getBoundingClientRect();
      if (!(rect.width > 1 && rect.height > 1)) return null;
      var activeKey = panel.getAttribute('data-scope-active-key');
      var focusKey = panel.getAttribute('data-scope-focus-key');
      if (activeKey == null) {
        var wrap = null;
        try { wrap = panel.closest ? panel.closest('.scope-wrap') : null; } catch (e0) {}
        if (wrap) activeKey = wrap.getAttribute('data-scope-active-key');
      }
      var rows = [];
      var opts = panel.querySelectorAll('.scope-option');
      for (var i = 0; i < opts.length; i++) {
        var o = opts[i];
        var r = o.getBoundingClientRect();
        if (!(r.width > 0 && r.height > 0)) continue;
        var key = o.getAttribute('data-scope-key');
        if (key == null || key === '') {
          key = (o.getAttribute('aria-selected') === 'true')
            ? ('__selected_' + i) : ('__row_' + i);
        }
        var titleEl = o.querySelector('.scope-option__title');
        var label = String((titleEl && titleEl.textContent) ||
          o.getAttribute('title') || o.textContent || '')
          .replace(/\s+/g, ' ').trim().slice(0, 120);
        if (!label) label = String(key);
        rows.push({
          value: String(key), label: label, el: o, titleEl: titleEl, rect: r
        });
      }
      if (activeKey == null) {
        for (var j = 0; j < rows.length; j++) {
          if (rows[j].el.getAttribute('aria-selected') === 'true') {
            activeKey = rows[j].value;
            break;
          }
        }
      }
      var bL = panel.clientLeft || 0;
      var bT = panel.clientTop || 0;
      var cW = panel.clientWidth || Math.max(1, rect.width - 2 * bL);
      var cH = panel.clientHeight || Math.max(1, rect.height - 2 * bT);
      var visLeft = rect.left + bL;
      var visTop = rect.top + bT;
      var visRight = visLeft + cW;
      var visBottom = visTop + cH;
      // Intersect the real list scroller viewport with the actual window.
      // Rect/portal coordinates are viewport CSS px (no page scroll, DPR or
      // visualViewport offsets applied a second time).
      try {
        var scroller = panel;
        var vw = root.innerWidth ||
          (document.documentElement && document.documentElement.clientWidth) || 0;
        var vh = root.innerHeight ||
          (document.documentElement && document.documentElement.clientHeight) || 0;
        if (vw > 0) {
          visLeft = Math.max(visLeft, 0);
          visRight = Math.min(visRight, vw);
        }
        if (vh > 0) {
          visTop = Math.max(visTop, 0);
          visBottom = Math.min(visBottom, vh);
        }
        if (scroller && scroller.getBoundingClientRect) {
          var sr = scroller.getBoundingClientRect();
          var sl = sr.left + (scroller.clientLeft || 0);
          var st = sr.top + (scroller.clientTop || 0);
          visLeft = Math.max(visLeft, sl);
          visTop = Math.max(visTop, st);
          if (scroller.clientWidth) visRight = Math.min(visRight, sl + scroller.clientWidth);
          if (scroller.clientHeight) visBottom = Math.min(visBottom, st + scroller.clientHeight);
        }
      } catch (eVis) {}
      if (!(visRight > visLeft)) { visLeft = rect.left + bL; visRight = visLeft + cW; }
      if (!(visBottom > visTop)) { visTop = rect.top + bT; visBottom = visTop + cH; }
      return {
        rect: rect, rows: rows,
        activeKey: activeKey == null ? null : String(activeKey),
        focusKey: focusKey == null ? null : String(focusKey),
        borderL: bL, borderT: bT, clientW: cW, clientH: cH,
        visibleRect: {
          left: visLeft, top: visTop,
          right: visRight, bottom: visBottom
        }
      };
    }

    function setScopeRootGeometry(eff, snap) {
      var rect = snap.rect;
      // Root is a fixed portal on document.body; rect and fixed coordinates
      // are both viewport CSS pixels (no wrap offset and no visualViewport/DPR
      // re-application). The last geometry is intentionally kept when the
      // panel disappears so the closing animation stays on the panel surface.
      var left = rect.left;
      var top = rect.top;
      var w = Math.max(1, rect.width);
      var h = Math.max(1, rect.height);
      var sig = [left.toFixed(2), top.toFixed(2), w.toFixed(2), h.toFixed(2)].join(',');
      if (sig === eff.geomKey) return false;
      eff.geomKey = sig;
      eff.root.style.left = left.toFixed(2) + 'px';
      eff.root.style.top = top.toFixed(2) + 'px';
      eff.root.style.width = w.toFixed(2) + 'px';
      eff.root.style.height = h.toFixed(2) + 'px';
      return true;
    }

    function applyScopeRowLayout(eff, snap) {
      var decOpts = eff.root.querySelectorAll('.cui-ps-option');
      var originX = snap.rect.left + snap.borderL;
      var originY = snap.rect.top + snap.borderT;
      var rowsByKey = {};
      for (var rk = 0; rk < snap.rows.length; rk++) {
        rowsByKey[snap.rows[rk].value] = snap.rows[rk];
      }
      for (var i = 0; i < decOpts.length; i++) {
        var dec = decOpts[i];
        var decKey = dec.getAttribute('data-scope-key');
        var row = (decKey != null && rowsByKey[decKey]) ? rowsByKey[decKey] : snap.rows[i];
        if (!row) {
          dec.style.display = 'none';
          continue;
        }
        dec.setAttribute('data-scope-key', row.value);
        var realRect = row.rect;
        var os = null;
        try { os = getComputedStyle(row.el); } catch (e0) {}
        dec.style.position = 'absolute';
        // popup box origin is the panel border-box (root portal), while rows
        // were measured relative to the panel content origin (clientLeft/Top);
        // add the border offset back so decorative row boundaries match <=1px.
        dec.style.left = (realRect.left - originX + snap.borderL).toFixed(2) + 'px';
        dec.style.top = (realRect.top - originY + snap.borderT).toFixed(2) + 'px';
        dec.style.width = realRect.width.toFixed(2) + 'px';
        dec.style.height = realRect.height.toFixed(2) + 'px';
        dec.style.display = 'flex';
        dec.style.alignItems = 'center';
        dec.style.gap = '0';
        dec.style.padding = '0';
        dec.style.borderRadius = os ? os.borderRadius : '0';
        dec.style.backgroundColor = os ? os.backgroundColor : 'transparent';
        dec.style.color = os ? os.color : 'inherit';
        var textEl = dec.querySelector('.cui-ps-text');
        if (textEl) {
          var titleEl = row.titleEl || row.el;
          var tr = titleEl.getBoundingClientRect();
          var tcs = null;
          try { tcs = getComputedStyle(titleEl); } catch (e1) {}
          textEl.style.position = 'absolute';
          textEl.style.left = Math.max(0, tr.left - realRect.left).toFixed(2) + 'px';
          textEl.style.top = Math.max(0, tr.top - realRect.top).toFixed(2) + 'px';
          textEl.style.width = Math.max(1, tr.width || realRect.width).toFixed(2) + 'px';
          textEl.style.height = Math.max(1, tr.height || realRect.height).toFixed(2) + 'px';
          textEl.style.margin = '0';
          textEl.style.padding = '0';
          if (tcs) {
            textEl.style.whiteSpace = tcs.whiteSpace || 'nowrap';
            textEl.style.overflow = tcs.overflow || 'hidden';
            textEl.style.textOverflow = tcs.textOverflow || 'ellipsis';
          } else {
            textEl.style.whiteSpace = 'nowrap';
            textEl.style.overflow = 'hidden';
            textEl.style.textOverflow = 'ellipsis';
          }
          if (tcs) {
            textEl.style.fontFamily = tcs.fontFamily;
            textEl.style.fontSize = tcs.fontSize;
            textEl.style.fontWeight = tcs.fontWeight;
            textEl.style.fontStyle = tcs.fontStyle;
            textEl.style.lineHeight = tcs.lineHeight;
            textEl.style.letterSpacing = tcs.letterSpacing;
            textEl.style.color = tcs.color;
            textEl.style.textTransform = tcs.textTransform;
          }
        }
      }
    }

    function scopeActiveRow(snap, hoverKey) {
      var rows = snap.rows || [];
      var i;
      function rowByKey(k) {
        if (k == null) return null;
        var key = String(k);
        for (var j = 0; j < rows.length; j++) {
          if (rows[j].value === key) return rows[j];
        }
        return null;
      }
      // Explicit pointer hover is the current interaction target.
      if (hoverKey != null) {
        var hovered = rowByKey(hoverKey);
        if (hovered) return hovered;
      }
      // Selected/aria-selected row resolved by stable key first. The initial
      // keyboard focus on open equals the selected option, so a stale index 0
      // .active class on the global row can never steal the selected chat.
      var selected = null;
      var byActiveKey = rowByKey(snap.activeKey);
      if (byActiveKey && byActiveKey.el &&
          byActiveKey.el.getAttribute('aria-selected') === 'true') {
        selected = byActiveKey;
      }
      if (!selected) {
        for (i = 0; i < rows.length; i++) {
          if (rows[i].el && rows[i].el.getAttribute('aria-selected') === 'true') {
            selected = rows[i];
            break;
          }
        }
      }
      // Explicit keyboard focus (data-scope-focus-key differs from selected)
      // moves particles to the focused row while preserving selection.
      var focused = rowByKey(snap.focusKey);
      if (focused && selected && focused.value !== selected.value) return focused;
      if (selected) return selected;
      if (focused) return focused;
      // Fallbacks for older markup without focus/selected attributes.
      for (i = 0; i < rows.length; i++) {
        try {
          if (rows[i].el && rows[i].el.classList &&
              rows[i].el.classList.contains('active') &&
              rows[i].el.getAttribute('aria-selected') !== 'true') return rows[i];
        } catch (eA1) {}
      }
      for (i = 0; i < rows.length; i++) {
        try {
          if (rows[i].el && rows[i].el.classList &&
              rows[i].el.classList.contains('active')) return rows[i];
        } catch (eA) {}
      }
      if (byActiveKey) return byActiveKey;
      return rows.length ? rows[0] : null;
    }

    function scopeRowFocusRect(snap, row) {
      if (!row || !row.rect) return null;
      var clip = snap.visibleRect || {
        left: snap.rect.left + snap.borderL, top: snap.rect.top + snap.borderT,
        right: snap.rect.right, bottom: snap.rect.bottom
      };
      var l = Math.max(row.rect.left, clip.left);
      var t = Math.max(row.rect.top, clip.top);
      var r = Math.min(row.rect.right, clip.right);
      var b = Math.min(row.rect.bottom, clip.bottom);
      if (r - l < 2 || b - t < 2) return null;
      return {
        x: l - snap.rect.left, y: t - snap.rect.top,
        w: r - l, h: b - t
      };
    }

    function listOpeningRect(snap) {
      var rows = snap.rows.map(function (r) {
        return scopeRowFocusRect(snap, r);
      }).filter(Boolean);
      if (!rows.length) return null;
      var x = Math.min.apply(null, rows.map(function (r) { return r.x; }));
      var y = Math.min.apply(null, rows.map(function (r) { return r.y; }));
      var right = Math.max.apply(null, rows.map(function (r) { return r.x + r.w; }));
      var bottom = Math.max.apply(null, rows.map(function (r) { return r.y + r.h; }));
      return { x: x, y: y, w: right - x, h: bottom - y };
    }

    function openingSide(trigger, panel) {
      var t = trigger && trigger.getBoundingClientRect
        ? trigger.getBoundingClientRect() : { top: 0, height: 0 };
      return panel.top + panel.height / 2 < t.top + t.height / 2 ? 'top' : 'bottom';
    }

    function scopeRectSig(r) {
      return r ? [r.x.toFixed(1), r.y.toFixed(1),
        r.w.toFixed(1), r.h.toFixed(1)].join(',') : '';
    }

    function onScopeOpenComplete(eff, gen) {
      if (!eff || scopeEffect !== eff) return;
      if (gen != null && eff.openGen != null && gen !== eff.openGen) return;
      if (!eff.open) return;
      if (!eff.panel || !eff.panel.isConnected) return;
      eff.opening = false;
      if (eff.pendingFocus != null) {
        eff.pendingFocus = null;
        eff.inputPending = true;
        scheduleScopeSync(eff);
      }
    }

    function startScopeFollow(eff) {
      if (eff.followRaf) return;
      var step = function () {
        eff.followRaf = 0;
        if (scopeEffect !== eff || !eff.open || !eff.panel || !eff.panel.isConnected) return;
        syncScopePanel(eff, eff.panel);
        var now = (typeof performance !== 'undefined' && performance.now)
          ? performance.now() : Date.now();
        if (now < eff.followUntil) eff.followRaf = scopeRequestFrame(step);
      };
      eff.followRaf = scopeRequestFrame(step);
    }

    function prepareScopePanel(eff, panel) {
      if (!eff || scopeEffect !== eff || !panel || !panel.isConnected) return null;
      if (scopeStaticMode()) { closeScopeEffect(eff, true); return null; }
      var snap = scopePanelSnapshot(panel);
      if (!snap) return null;
      if (!panel.hasAttribute('data-placement') && !eff.open) {
        eff.readyFrames += 1;
        if (eff.readyFrames < 3) { scheduleScopeSync(eff); return null; }
      }
      eff.readyFrames = 0;
      var geomChanged = setScopeRootGeometry(eff, snap);
      copyScopePopupStyle(eff, panel);
      var activeRow = scopeActiveRow(snap, eff.activeHoverKey);
      var activeRowKey = activeRow ? activeRow.value : null;
      try {
        eff.root.setAttribute('data-scope-active-key',
          activeRowKey == null ? '' : String(activeRowKey));
      } catch (eAk) {}
      var focusRect = scopeRowFocusRect(snap, activeRow);
      var focusSig = scopeRectSig(focusRect);
      var focusChanged = focusSig !== eff.focusKey;
      var items = snap.rows.map(function (r) {
        return { value: r.value, label: r.label };
      });
      var itemsKey = items.map(function (it) {
        return it.value + '\u0001' + it.label;
      }).join('\u0002');
      var valueKey = snap.activeKey;
      var layoutKey = snap.rect.width.toFixed(1) + 'x' + snap.rect.height.toFixed(1) + '|' +
        snap.rows.map(function (r) {
          var t = r.titleEl ? r.titleEl.getBoundingClientRect() : r.rect;
          return r.value + ':' +
            (r.rect.left - snap.rect.left).toFixed(1) + ',' +
            (r.rect.top - snap.rect.top).toFixed(1) + ',' +
            r.rect.width.toFixed(1) + ',' + r.rect.height.toFixed(1) + ':' +
            (t.left - snap.rect.left).toFixed(1) + ',' +
            (t.top - snap.rect.top).toFixed(1) + ',' +
            t.width.toFixed(1) + ',' + t.height.toFixed(1);
        }).join('|');
      var changed = false;
      if (itemsKey !== eff.itemsKey || valueKey !== eff.valueKey) {
        eff.itemsKey = itemsKey;
        eff.valueKey = valueKey;
        try {
          eff.instance.setOptions({
            items: items, value: valueKey, disabled: false,
            overlay: true, passive: true
          });
        } catch (e0) {}
        changed = true;
      }
      if (layoutKey !== eff.layoutKey) {
        eff.layoutKey = layoutKey;
        applyScopeRowLayout(eff, snap);
        changed = true;
      }
      var inputPending = !!eff.inputPending;
      eff.inputPending = false;
      return {
        snap: snap, items: items, activeRowKey: activeRowKey,
        focusRect: focusRect, focusSig: focusSig, focusChanged: focusChanged,
        geomChanged: geomChanged, changed: changed, inputPending: inputPending
      };
    }

    function openScopePanel(eff, prep) {
      if (!prep.items.length) {
        closeScopeEffect(eff, true);
        return;
      }
      var area = listOpeningRect(prep.snap);
      if (!area) return;
      var gen = (eff.openGen || 0) + 1;
      eff.openGen = gen;
      eff.opening = true;
      eff.pendingFocus = null;
      eff.focusKey = '';
      eff.openingAreaKey = scopeRectSig(area);
      eff.activeRowKey = prep.activeRowKey;
      try {
        eff.instance.setOptions({
          side: openingSide(eff.trig, prep.snap.rect),
          onOpenComplete: function () { onScopeOpenComplete(eff, gen); }
        });
        eff.instance.setFocusRect(area);
        eff.instance.open();
        eff.open = true;
        scopeEffectOpen = true;
        eff.closing = false;
        eff.activeRowKey = prep.activeRowKey;
        var now = (typeof performance !== 'undefined' && performance.now)
          ? performance.now() : Date.now();
        eff.followUntil = now + 800;
        startScopeFollow(eff);
      } catch (e1) {
        eff.opening = false;
        eff.open = false;
        scopeEffectOpen = false;
      }
    }

    function syncScopePanel(eff, panel) {
      if (!eff || scopeEffect !== eff || !panel || !panel.isConnected) return;
      var prep = prepareScopePanel(eff, panel);
      if (!prep) return;
      if (!eff.open) {
        if (!prep.items.length) {
          closeScopeEffect(eff, true);
          return;
        }
        if (eff.opening) {
          if (prep.inputPending) {
            eff.pendingFocus = prep.activeRowKey == null ? '' : prep.activeRowKey;
          }
          if (prep.geomChanged || prep.changed) {
            try { eff.instance.relayout(); } catch (eRel) {}
          }
          return;
        }
        openScopePanel(eff, prep);
        return;
      }
      if (!prep.items.length) {
        closeScopeEffect(eff, true);
        return;
      }
      if (eff.opening) {
        // Opening animation owns the whole visible list area; remember only
        // the last real user input until the transition actually completes.
        if (prep.inputPending) {
          eff.pendingFocus = prep.activeRowKey == null ? '' : prep.activeRowKey;
        }
        if (prep.geomChanged || prep.changed) {
          var openArea = listOpeningRect(prep.snap);
          var openSig = scopeRectSig(openArea);
          if (openArea && openSig !== eff.openingAreaKey) {
            eff.openingAreaKey = openSig;
            try { eff.instance.setFocusRect(openArea); } catch (eArea) {}
          } else {
            try { eff.instance.relayout(); } catch (eRel2) {}
          }
        }
        return;
      }
      syncScopeFocus(eff, prep);
    }

    function syncScopeFocus(eff, prep) {
      var keyChanged = prep.activeRowKey !== eff.activeRowKey;
      eff.activeRowKey = prep.activeRowKey;
      if (prep.inputPending) {
        if (prep.focusChanged && prep.focusRect) {
          try { eff.instance.setFocusRect(prep.focusRect); } catch (eFr) {}
        }
        eff.focusKey = prep.focusSig;
        if ((keyChanged || prep.focusChanged) && prep.focusRect) {
          try { eff.instance.pulse(); } catch (ePulse) {}
        }
      }
      if (prep.geomChanged || prep.changed) {
        try { eff.instance.relayout(); } catch (e2) {}
      }
    }

    function closeScopeEffect(eff, immediate) {
      if (!eff) return;
      detachScopePanel(eff);
      eff.opening = false;
      eff.pendingFocus = null;
      eff.inputPending = false;
      eff.openGen = (eff.openGen || 0) + 1;
      if (eff.followRaf) { scopeCancelFrame(eff.followRaf); eff.followRaf = 0; }
      if (eff.syncRaf) { scopeCancelFrame(eff.syncRaf); eff.syncRaf = 0; }
      if (eff.open) {
        eff.open = false;
        scopeEffectOpen = false;
        try { eff.instance.close(); } catch (e0) {}
      }
      if (immediate || scopeStaticMode()) { destroyScopeEffect(); return; }
      eff.closing = true;
      if (eff.closeTimer) clearTimeout(eff.closeTimer);
      var outputCanvas = eff.root.querySelector('.cui-ps-canvas');
      var checkClosed = function () {
        eff.closeCheckRaf = 0;
        if (scopeEffect !== eff) return;
        var finished = !eff.root.isConnected ||
          (outputCanvas && outputCanvas.style.display === 'none');
        if (finished) { destroyScopeEffect(); return; }
        eff.closeCheckRaf = scopeRequestFrame(checkClosed);
      };
      eff.closeCheckRaf = scopeRequestFrame(checkClosed);
      eff.closeTimer = setTimeout(function () {
        eff.closeTimer = 0;
        if (scopeEffect === eff && !eff.open) destroyScopeEffect();
      }, 2000);
    }

    function syncScopeEffect() {
      var wrap = null, trig = null;
      try {
        wrap = document.querySelector('.scope-wrap');
        trig = wrap ? wrap.querySelector('.scope-trigger') : null;
      } catch (e) {}
      if (!wrap || !trig) { destroyScopeEffect(); return; }
      var panel = null;
      try { panel = document.querySelector('#scope-panel'); } catch (e4) {}
      if (panel && (!panel.isConnected || (wrap.contains && !wrap.contains(panel)))) panel = null;
      if (!panel) {
        if (scopeEffect && !scopeEffect.closing) closeScopeEffect(scopeEffect, false);
        return;
      }
      if (scopeStaticMode()) {
        if (scopeEffect) closeScopeEffect(scopeEffect, true);
        return;
      }
      var needNew = !scopeEffect || scopeEffectTrigger !== trig ||
        !scopeEffect.root.isConnected || scopeEffect.closing ||
        scopeEffect.panel !== panel;
      if (needNew) {
        if (scopeEffect) destroyScopeEffect();
        var created = createScopeEffect(wrap, trig, panel);
        if (!created) return;
        scopeEffect = created;
        scopeEffectTrigger = trig;
        attachScopeWatchers(created, panel);
      }
      var pr = null;
      try { pr = panel.getBoundingClientRect(); } catch (e6) {}
      var placement = panel.getAttribute ? panel.getAttribute('data-placement') : '';
      if ((!pr || pr.width <= 1 || pr.height <= 1 || !placement) && !scopeEffect.open) {
        scopeEffect.readyFrames += 1;
        if (scopeEffect.readyFrames < 3) { scheduleScopeSync(scopeEffect); return; }
      }
      syncScopePanel(scopeEffect, panel);
    }

    // ── shared passive Canvas UI layer + list/static choice adapters ───────
    function portalZFor(host) {
      var max = 0;
      try {
        var el = host;
        while (el && el !== document.body && el !== document.documentElement) {
          var cs = getComputedStyle(el);
          var z = parseInt(cs.zIndex, 10);
          if (!isNaN(z) && cs.position && cs.position !== 'static') {
            max = Math.max(max, z);
          }
          el = el.parentElement;
        }
      } catch (e) {}
      return Math.max(52, max + 1);
    }

    function moveFxLayer(layer, rect) {
      if (!layer || !layer.root || !layer.root.parentNode) return;
      var w = Math.max(1, rect.width);
      var h = Math.max(1, rect.height);
      layer.root.style.position = 'fixed';
      layer.root.style.left = rect.left.toFixed(2) + 'px';
      layer.root.style.top = rect.top.toFixed(2) + 'px';
      layer.root.style.width = w.toFixed(2) + 'px';
      layer.root.style.height = h.toFixed(2) + 'px';
      layer.left = rect.left;
      layer.top = rect.top;
      layer.width = w;
      layer.height = h;
    }

    function createFxLayer(spec) {
      var host = spec && spec.host;
      if (!host || !host.isConnected || !root.NeuralVendor) return null;
      var rootEl = document.createElement('div');
      rootEl.className = 'nc-scope-select-effect nc-fx-select-effect nc-select ' +
        (spec.kind === 'choice' ? 'nc-fx-choice-effect' : 'nc-fx-list-effect');
      rootEl.setAttribute('aria-hidden', 'true');
      rootEl.setAttribute('inert', '');
      rootEl.setAttribute('data-fx-portal', '');
      rootEl.setAttribute('data-fx-portal-kind', spec.kind || 'list');
      var hostName = String(host.id || host.className || '');
      if (!hostName && host.hasAttribute) {
        if (host.hasAttribute('data-roles-list')) hostName = 'roles-list';
        else if (host.hasAttribute('data-fx-tabs')) hostName = 'fx-tabs';
      }
      rootEl.setAttribute('data-fx-host', hostName);
      rootEl.style.position = 'fixed';
      rootEl.style.pointerEvents = 'none';
      rootEl.style.zIndex = String(portalZFor(host));
      var portal = document.body || host;
      portal.appendChild(rootEl);
      var inst = null;
      var items = (spec.items || []).map(function (it) {
        return { value: String(it.value), label: String(it.label == null ? it.value : it.label),
          disabled: !!it.disabled, group: it.group || '' };
      });
      try {
        inst = root.NeuralVendor.createParticleSelect({ root: rootEl }, {
          items: items,
          value: spec.value == null ? null : String(spec.value),
          label: '',
          placeholder: '',
          ariaLabel: '',
          disabled: false,
          color: '#a9c6ff',
          mode: 'particle',
          particleSize: 3,
          spread: 0.5,
          turbulence: 0.5,
          shade: 0.5,
          speed: 1,
          swatches: false,
          side: spec.side || 'bottom',
          overlay: true,
          passive: true,
          onChange: function () { /* animation never mutates model */ },
          onOpenChange: function (open) {
            try { notifySelectOpen(open, host); } catch (eN) {}
          }
        });
      } catch (eCreate) { inst = null; }
      if (!inst) {
        if (rootEl.parentNode) rootEl.parentNode.removeChild(rootEl);
        return null;
      }
      var popup = rootEl.querySelector('.cui-ps-popup');
      var trigger = rootEl.querySelector('.cui-ps-trigger');
      if (trigger) {
        trigger.setAttribute('tabindex', '-1');
        trigger.setAttribute('aria-hidden', 'true');
        trigger.removeAttribute('role');
        trigger.removeAttribute('aria-haspopup');
      }
      if (popup) {
        popup.setAttribute('aria-hidden', 'true');
        popup.removeAttribute('role');
        popup.setAttribute('tabindex', '-1');
      }
      var layer = {
        root: rootEl, instance: inst, popup: popup, trigger: trigger,
        host: host, kind: spec.kind || 'list', value: spec.value
      };
      moveFxLayer(layer, spec.rect);
      return layer;
    }

    function destroyFxLayer(layer) {
      if (!layer) return;
      try { if (layer.instance) layer.instance.destroy(); } catch (e1) {}
      try {
        if (layer.root && layer.root.parentNode) layer.root.parentNode.removeChild(layer.root);
      } catch (e2) {}
    }

    function rectSigOf(r) {
      return r ? [r.x.toFixed(1), r.y.toFixed(1),
        r.w.toFixed(1), r.h.toFixed(1)].join(',') : '';
    }

    function specRows(panel, spec) {
      var list = [];
      try { list = Array.from(panel.querySelectorAll(spec.rowSelector)); } catch (e) { list = []; }
      return list;
    }

    function rowKeyOf(spec, row, index, rows) {
      var key = null;
      if (spec.key) {
        try { key = spec.key(row, index); } catch (eK) {}
      }
      if (key == null) {
        key = row.getAttribute && (row.getAttribute('data-fx-key') ||
          row.getAttribute('data-key') || row.getAttribute('data-scope-key') ||
          row.getAttribute('data-palette-item') || row.getAttribute('data-oversight-key') ||
          row.getAttribute('data-roles-key') || row.getAttribute('data-cog-omni-item') ||
          row.getAttribute('data-cog-search-item'));
      }
      if (key == null) key = row.id || null;
      if (key == null) {
        var t = String(row.textContent || '').replace(/\s+/g, ' ').trim();
        key = t ? t.slice(0, 80) : ('row_' + index);
      }
      // Guarantee uniqueness in the visible list while preserving stable keys.
      var base = String(key);
      key = base;
      var dup = 0;
      for (var i = 0; i < index; i++) {
        var prev = null;
        try { prev = rows[i] && rows[i].__fxKey; } catch (eP) {}
        if (prev === key) { dup++; }
      }
      if (dup) key = base + '#' + dup;
      try { row.__fxKey = key; } catch (eM) {}
      return String(key);
    }

    function rowIsSelected(spec, row) {
      if (spec.selected) {
        try { return !!spec.selected(row); } catch (e0) {}
      }
      try {
        if (row.getAttribute('aria-selected') === 'true') return true;
        if (row.getAttribute('aria-checked') === 'true') return true;
        if (row.getAttribute('aria-pressed') === 'true') return true;
        if (row.classList && (row.classList.contains('is-active') ||
            row.classList.contains('active') || row.classList.contains('btn-accent'))) return true;
        if (row.getAttribute('data-active-filter') === '1') return true;
      } catch (e1) {}
      return false;
    }

    function genericListSnapshot(ad) {
      var panel = ad.panel;
      var rect = panel.getBoundingClientRect();
      if (!(rect.width > 1 && rect.height > 1)) return null;
      var bL = panel.clientLeft || 0;
      var bT = panel.clientTop || 0;
      var cW = panel.clientWidth || Math.max(1, rect.width - 2 * bL);
      var cH = panel.clientHeight || Math.max(1, rect.height - 2 * bT);
      var vis = {
        left: rect.left + bL, top: rect.top + bT,
        right: rect.left + bL + cW, bottom: rect.top + bT + cH
      };
      try {
        var vw = root.innerWidth ||
          (document.documentElement && document.documentElement.clientWidth) || 0;
        var vh = root.innerHeight ||
          (document.documentElement && document.documentElement.clientHeight) || 0;
        if (vw > 0) { vis.left = Math.max(vis.left, 0); vis.right = Math.min(vis.right, vw); }
        if (vh > 0) { vis.top = Math.max(vis.top, 0); vis.bottom = Math.min(vis.bottom, vh); }
      } catch (eV) {}
      if (!(vis.right > vis.left)) { vis.left = rect.left + bL; vis.right = vis.left + cW; }
      if (!(vis.bottom > vis.top)) { vis.top = rect.top + bT; vis.bottom = vis.top + cH; }
      var rawRows = specRows(panel, ad.spec);
      var rows = [];
      for (var i = 0; i < rawRows.length; i++) {
        var el = rawRows[i];
        var r = el.getBoundingClientRect();
        if (!(r.width > 0 && r.height > 0)) continue;
        var l = Math.max(r.left, vis.left);
        var t = Math.max(r.top, vis.top);
        var rr = Math.min(r.right, vis.right);
        var bb = Math.min(r.bottom, vis.bottom);
        if (rr - l < 2 || bb - t < 2) continue;
        var key = rowKeyOf(ad.spec, el, i, rawRows);
        var titleEl = el.querySelector && (el.querySelector('.scope-option__title') ||
          el.querySelector('.palette-row-title') || el.querySelector('.roles-item__name') ||
          el.querySelector('.cog-omni__row-title') || el.querySelector('.cog-search-results__title'));
        var label = String((titleEl && titleEl.textContent) || el.getAttribute('title') ||
          el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 120) || key;
        rows.push({
          value: key, label: label, el: el, rect: r,
          clipped: { left: l, top: t, right: rr, bottom: bb },
          selected: rowIsSelected(ad.spec, el)
        });
      }
      var activeRow = null;
      if (ad.activeHoverKey != null) {
        for (var h = 0; h < rows.length; h++) {
          if (rows[h].value === ad.activeHoverKey) { activeRow = rows[h]; break; }
        }
      }
      if (!activeRow) {
        for (var s = 0; s < rows.length; s++) {
          if (rows[s].selected) { activeRow = rows[s]; break; }
        }
      }
      if (!activeRow && ad.spec.focused) {
        try { activeRow = ad.spec.focused(rows, panel) || null; } catch (eF) {}
      }
      if (!activeRow && rows.length) {
        try {
          var activeEl = document.activeElement;
          if (activeEl) {
            for (var f = 0; f < rows.length; f++) {
              if (rows[f].el === activeEl || rows[f].el.contains(activeEl)) {
                activeRow = rows[f]; break;
              }
            }
          }
        } catch (eA) {}
      }
      if (!activeRow) activeRow = rows.length ? rows[0] : null;
      return {
        rect: rect, visibleRect: vis, rows: rows,
        activeKey: activeRow ? activeRow.value : null,
        activeRow: activeRow
      };
    }

    function rowFocusRect(snap, row) {
      if (!row) return null;
      var c = row.clipped;
      var l = Math.max(row.rect.left, snap.visibleRect.left);
      var t = Math.max(row.rect.top, snap.visibleRect.top);
      var r = Math.min(row.rect.right, snap.visibleRect.right);
      var b = Math.min(row.rect.bottom, snap.visibleRect.bottom);
      if (r - l < 2 || b - t < 2) return null;
      return {
        x: l - snap.rect.left, y: t - snap.rect.top,
        w: r - l, h: b - t
      };
    }

    function listOpeningArea(rows, snap) {
      var rects = [];
      for (var i = 0; i < rows.length; i++) {
        var fr = rowFocusRect(snap, rows[i]);
        if (fr) rects.push(fr);
      }
      if (!rects.length) return null;
      var x = rects[0].x, y = rects[0].y;
      var right = rects[0].x + rects[0].w, bottom = rects[0].y + rects[0].h;
      for (var j = 1; j < rects.length; j++) {
        x = Math.min(x, rects[j].x); y = Math.min(y, rects[j].y);
        right = Math.max(right, rects[j].x + rects[j].w);
        bottom = Math.max(bottom, rects[j].y + rects[j].h);
      }
      return { x: x, y: y, w: right - x, h: bottom - y };
    }

    function keyForRowTarget(ad, target) {
      if (!target) return null;
      var row = null;
      try { row = target.closest ? target.closest(ad.spec.rowSelector) : null; } catch (e0) {}
      if (!row || !ad.panel.contains(row)) return null;
      var list = specRows(ad.panel, ad.spec);
      for (var i = 0; i < list.length; i++) {
        if (list[i] === row) return rowKeyOf(ad.spec, row, i, list);
      }
      return null;
    }

    function listEffectFor(ad) {
      if (ad.effect) return ad.effect;
      var snap = genericListSnapshot(ad);
      if (!snap) return null;
      ad.effect = createFxLayer({
        kind: 'list', host: ad.panel, rect: snap.rect,
        items: snap.rows.map(function (r) { return { value: r.value, label: r.label }; }),
        value: snap.activeKey, onOpenChange: null
      });
      return ad.effect;
    }

    function openListAdapter(ad, snap) {
      if (!snap.rows.length) return;
      listEffectFor(ad);
      if (!ad.effect) return;
      var area = listOpeningArea(snap.rows, snap);
      if (!area) return;
      var gen = (ad.openGen || 0) + 1;
      ad.openGen = gen;
      ad.opening = true;
      ad.pendingFocus = null;
      ad.focusKey = '';
      ad.activeRowKey = snap.activeKey;
      moveFxLayer(ad.effect, snap.rect);
      var side = ad.trigger && ad.trigger.getBoundingClientRect
        ? openingSide(ad.trigger, snap.rect) : 'bottom';
      try {
        ad.effect.instance.setOptions({
          items: snap.rows.map(function (r) { return { value: r.value, label: r.label }; }),
          value: snap.activeKey,
          side: side,
          overlay: true,
          passive: true,
          onOpenComplete: function () { onListOpened(ad, gen); }
        });
        ad.effect.value = snap.activeKey;
        ad.effect.instance.setFocusRect(area);
        ad.effect.instance.open();
        ad.open = true;
        var now = (typeof performance !== 'undefined' && performance.now)
          ? performance.now() : Date.now();
        ad.followUntil = now + 800;
        startListFollow(ad);
      } catch (eOpen) {
        ad.opening = false;
        ad.open = false;
      }
    }

    function onListOpened(ad, gen) {
      if (!ad || ad.dead || ad.openGen !== gen || !ad.panel.isConnected) return;
      if (!ad.open) return;
      ad.opening = false;
      if (ad.pendingFocus != null) {
        ad.pendingFocus = null;
        ad.inputPending = true;
        scheduleListAdapter(ad);
      }
    }

    function startListFollow(ad) {
      if (ad.followRaf) return;
      var step = function () {
        ad.followRaf = 0;
        if (ad.dead || !ad.panel.isConnected) return;
        syncListAdapter(ad);
        var now = (typeof performance !== 'undefined' && performance.now)
          ? performance.now() : Date.now();
        if (now < ad.followUntil) ad.followRaf = scopeRequestFrame(step);
      };
      ad.followRaf = scopeRequestFrame(step);
    }

    function destroyListEffect(ad) {
      if (!ad) return;
      if (ad.effect) { destroyFxLayer(ad.effect); ad.effect = null; }
      ad.open = false;
      ad.opening = false;
      ad.pendingFocus = null;
      ad.openGen = (ad.openGen || 0) + 1;
      ad.itemsKey = null;
      ad.valueKey = null;
      ad.focusKey = '';
      ad.activeRowKey = null;
    }

    function syncListAdapter(ad) {
      if (!ad || ad.dead) return;
      if (!ad.panel.isConnected) { destroyListAdapter(ad); return; }
      if (scopeStaticMode()) { destroyListEffect(ad); return; }
      var snap = genericListSnapshot(ad);
      if (!snap) { destroyListEffect(ad); return; }
      if (!snap.rows.length) {
        destroyListEffect(ad);
        return;
      }
      if (ad.effect) moveFxLayer(ad.effect, snap.rect);
      if (ad.trigger && ad.trigger.isConnected) {
        var tr = ad.trigger.getBoundingClientRect();
        ad.triggerRect = tr;
      }
      var inputPending = !!ad.inputPending;
      ad.inputPending = false;
      var activeKey = snap.activeKey;
      var focusRect = rowFocusRect(snap, snap.activeRow);
      var focusSig = rectSigOf(focusRect);
      var items = snap.rows.map(function (r) {
        return { value: r.value, label: r.label };
      });
      var itemsKey = snap.rows.map(function (r) {
        return r.value + '\u0001' + r.label;
      }).join('\u0002');
      var valueKey = activeKey;
      var focusChanged = focusSig !== ad.focusKey;
      var keyChanged = activeKey !== ad.activeRowKey;

      if (ad.spec.mode === 'selection') {
        ad.activeRowKey = activeKey;
        if (!ad.effect) {
          // permanent lists do not own an opening animation or a live layer
          // until a real selection change happens.
          if (inputPending && (keyChanged || focusChanged) && focusRect) {
            ad.focusKey = focusSig;
            pulseListRow(ad, snap, focusRect);
          }
          return;
        }
        if (inputPending) {
          if (focusRect && (focusChanged || keyChanged)) {
            try { ad.effect.instance.setFocusRect(focusRect); } catch (eFs) {}
            ad.focusKey = focusSig;
            pulseListRow(ad, snap, focusRect);
          } else if (focusRect) {
            ad.focusKey = focusSig;
          }
        }
        return;
      }

      if (!ad.effect) {
        listEffectFor(ad);
        if (!ad.effect) return;
        ad.itemsKey = itemsKey;
        ad.valueKey = valueKey;
        try {
          ad.effect.instance.setOptions({
            items: items, value: valueKey, disabled: false,
            overlay: true, passive: true
          });
        } catch (eInit) {}
      }
      var geomChanged = !ad.effect ||
        Math.abs((ad.effect.left || 0) - snap.rect.left) > 0.25 ||
        Math.abs((ad.effect.top || 0) - snap.rect.top) > 0.25 ||
        Math.abs((ad.effect.width || 0) - snap.rect.width) > 0.25 ||
        Math.abs((ad.effect.height || 0) - snap.rect.height) > 0.25;
      if (ad.effect) moveFxLayer(ad.effect, snap.rect);
      var changed = false;
      if (itemsKey !== ad.itemsKey || valueKey !== ad.valueKey) {
        ad.itemsKey = itemsKey;
        ad.valueKey = valueKey;
        if (!ad.opening) {
          try {
            ad.effect.instance.setOptions({
              items: items, value: valueKey, disabled: false,
              overlay: true, passive: true
            });
          } catch (e0) {}
        }
        changed = true;
      }

      if (!ad.open) {
        if (ad.opening) return;
        openListAdapter(ad, snap);
        return;
      }
      if (ad.opening) {
        if (inputPending) ad.pendingFocus = activeKey == null ? '' : activeKey;
        if (geomChanged || changed) {
          try { ad.effect.instance.relayout(); } catch (eRel) {}
        }
        return;
      }
      ad.activeRowKey = activeKey;
      if (inputPending) {
        if (focusRect && (focusChanged || keyChanged)) {
          try { ad.effect.instance.setFocusRect(focusRect); } catch (eFr) {}
          ad.focusKey = focusSig;
          if (focusRect) {
            try { ad.effect.instance.pulse(); } catch (eP) {}
          }
        }
      }
      if (geomChanged || changed) {
        try { ad.effect.instance.relayout(); } catch (eR2) {}
      }
    }

    function pulseListRow(ad, snap, focusRect) {
      if (!ad.effect) {
        listEffectFor(ad);
        if (!ad.effect) return;
      }
      try {
        ad.effect.instance.setOptions({
          items: snap.rows.map(function (r) { return { value: r.value, label: r.label }; }),
          value: snap.activeKey,
          disabled: false, overlay: true, passive: true
        });
        ad.effect.instance.setFocusRect(focusRect);
        ad.effect.instance.pulse();
      } catch (ePulse) {}
    }

    function scheduleListAdapter(ad) {
      if (!ad || ad.dead || ad.raf) return;
      ad.raf = scopeRequestFrame(function () {
        ad.raf = 0;
        if (!ad.dead) syncListAdapter(ad);
      });
    }

    function bindAdapterListener(ad, target, type, fn, opts) {
      try { target.addEventListener(type, fn, opts || false); } catch (e0) {}
      ad.listeners.push([target, type, fn, opts || false]);
    }

    function createListAdapter(panel, spec, trigger) {
      var ad = {
        panel: panel, spec: spec, trigger: trigger || null, dead: false,
        effect: null, mo: null, ro: null, raf: 0, followRaf: 0,
        open: false, opening: false, openGen: 0, pendingFocus: null,
        inputPending: false, activeHoverKey: null, activeRowKey: null,
        focusKey: '', itemsKey: null, valueKey: null, followUntil: 0,
        listeners: []
      };
      if (spec.mode === 'selection') ad.effect = null;
      bindAdapterListener(ad, panel, 'scroll', function () { scheduleListAdapter(ad); }, { passive: true });
      bindAdapterListener(ad, panel, 'pointermove', function (ev) {
        var key = keyForRowTarget(ad, ev && ev.target);
        if (key !== ad.activeHoverKey) {
          ad.activeHoverKey = key;
          ad.inputPending = key != null;
          scheduleListAdapter(ad);
        }
      }, { passive: true });
      bindAdapterListener(ad, panel, 'pointerdown', function (ev) {
        var key = keyForRowTarget(ad, ev && ev.target);
        if (key != null) {
          ad.activeHoverKey = key;
          ad.inputPending = true;
          scheduleListAdapter(ad);
        }
      }, { capture: true, passive: true });
      bindAdapterListener(ad, panel, 'pointerleave', function () {
        if (ad.activeHoverKey != null) {
          ad.activeHoverKey = null;
          ad.inputPending = false;
          scheduleListAdapter(ad);
        }
      }, { passive: true });
      bindAdapterListener(ad, panel, 'keydown', function (ev) {
        var k = ev && ev.key;
        if (k === 'ArrowDown' || k === 'ArrowUp' || k === 'Home' || k === 'End') {
          ad.activeHoverKey = null;
          ad.inputPending = true;
          scheduleListAdapter(ad);
        } else if (k === 'Enter' || k === ' ') {
          ad.activeHoverKey = null;
          ad.inputPending = true;
          scheduleListAdapter(ad);
        }
      }, { capture: true, passive: true });
      bindAdapterListener(ad, panel, 'click', function (ev) {
        var key = keyForRowTarget(ad, ev && ev.target);
        if (key != null) {
          ad.activeHoverKey = key;
          ad.inputPending = true;
          scheduleListAdapter(ad);
        }
      }, { capture: true, passive: true });
      bindAdapterListener(ad, panel, 'input', function (ev) {
        // Query/filter typing updates rows/layout keyed; it never replays the
        // opening nor copies typed text into the effect layer.
        var t = ev && ev.target;
        var tag = String((t && t.tagName) || '').toUpperCase();
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
          ad.activeHoverKey = null;
          ad.inputPending = false;
        }
        scheduleListAdapter(ad);
      }, { capture: true, passive: true });
      if (typeof MutationObserver === 'function') {
        ad.mo = new MutationObserver(function () { scheduleListAdapter(ad); });
        try {
          ad.mo.observe(panel, {
            childList: true, subtree: true, characterData: true,
            attributes: true,
            attributeFilter: ['class', 'style', 'hidden', 'aria-selected',
              'aria-checked', 'aria-pressed', 'disabled', 'data-placement']
          });
        } catch (eMo) {}
      }
      if (typeof ResizeObserver === 'function') {
        ad.ro = new ResizeObserver(function () { scheduleListAdapter(ad); });
        try { ad.ro.observe(panel); } catch (eRo) {}
        if (trigger) { try { ad.ro.observe(trigger); } catch (eRo2) {} }
      }
      bindAdapterListener(ad, window, 'resize', function () { scheduleListAdapter(ad); }, { passive: true });
      bindAdapterListener(ad, window, 'orientationchange', function () { scheduleListAdapter(ad); }, { passive: true });
      try {
        if (window.visualViewport && window.visualViewport.addEventListener) {
          bindAdapterListener(ad, window.visualViewport, 'resize', function () { scheduleListAdapter(ad); }, { passive: true });
          bindAdapterListener(ad, window.visualViewport, 'scroll', function () { scheduleListAdapter(ad); }, { passive: true });
        }
      } catch (eVV) {}
      bindAdapterListener(ad, document, 'scroll', function (ev) {
        var t = ev && ev.target;
        if (t && panel.contains && panel.contains(t)) return;
        scheduleListAdapter(ad);
      }, { capture: true, passive: true });
      listAdapters.set(panel, ad);
      var owner = { kind: 'list', el: panel, panel: panel, trigger: trigger || null,
        adapter: ad, elements: [panel] };
      choiceOwners.set(panel, owner);
      if (trigger) {
        owner.elements.push(trigger);
        choiceOwners.set(trigger, owner);
      }
      ad.owner = owner;
      syncListAdapter(ad);
      return ad;
    }

    function destroyListAdapter(ad) {
      if (!ad || ad.dead) return;
      ad.dead = true;
      if (ad.raf) { scopeCancelFrame(ad.raf); ad.raf = 0; }
      if (ad.followRaf) { scopeCancelFrame(ad.followRaf); ad.followRaf = 0; }
      if (ad.mo) { try { ad.mo.disconnect(); } catch (e0) {} ad.mo = null; }
      if (ad.ro) { try { ad.ro.disconnect(); } catch (e1) {} ad.ro = null; }
      for (var i = 0; i < ad.listeners.length; i++) {
        var l = ad.listeners[i];
        try { l[0].removeEventListener(l[1], l[2], l[3]); } catch (e2) {}
      }
      ad.listeners = [];
      destroyListEffect(ad);
      if (listAdapters.get(ad.panel) === ad) listAdapters.delete(ad.panel);
      var owner = ad.owner || choiceOwners.get(ad.panel);
      if (owner && owner.adapter === ad) {
        var els = owner.elements || [ad.panel, owner.trigger];
        for (var oi = 0; oi < els.length; oi++) {
          if (els[oi] && choiceOwners.get(els[oi]) === owner) choiceOwners.delete(els[oi]);
        }
      }
    }

    function assignListTrigger(ad, trigger) {
      if (!ad || !trigger || ad.trigger === trigger) return;
      var owner = ad.owner || choiceOwners.get(ad.panel);
      if (ad.trigger && choiceOwners.get(ad.trigger) === owner) {
        choiceOwners.delete(ad.trigger);
      }
      ad.trigger = trigger;
      if (owner) {
        owner.trigger = trigger;
        if (owner.elements.indexOf(trigger) < 0) owner.elements.push(trigger);
        choiceOwners.set(trigger, owner);
      }
    }

    // ── static choice groups (tabs, filters, mode pickers) ─────────────────
    function staticActiveItem(group) {
      var items = [];
      try {
        items = Array.from(group.querySelectorAll(
          'button, [role="tab"], [role="radio"], [role="option"], a[role="button"], .shop-segment'
        ));
      } catch (e0) { items = []; }
      var firstVisible = null;
      for (var i = 0; i < items.length; i++) {
        var el = items[i];
        if (!el || el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
        var r = el.getBoundingClientRect();
        if (!(r.width > 1 && r.height > 1)) continue;
        if (!firstVisible) firstVisible = el;
        if (rowIsSelected({}, el)) return el;
      }
      return firstVisible;
    }

    function pulseStaticChoice(ad, item) {
      if (!ad || !item || !item.isConnected) return;
      var r = item.getBoundingClientRect();
      if (!(r.width > 1 && r.height > 1)) return;
      var layer = ad.effect;
      if (!layer) {
        layer = createFxLayer({
          kind: 'choice', host: item, rect: r,
          items: [{ value: 'choice', label: '' }], value: 'choice'
        });
        if (!layer) return;
        ad.effect = layer;
      } else {
        if (!layer.root.isConnected && document.body) document.body.appendChild(layer.root);
        moveFxLayer(layer, r);
        layer.root.style.zIndex = String(portalZFor(item));
      }
      try {
        layer.instance.setOptions({
          items: [{ value: 'choice', label: '' }], value: 'choice',
          disabled: false, overlay: true, passive: true
        });
        layer.instance.setFocusRect({ x: 0, y: 0, w: r.width, h: r.height });
        layer.instance.pulse();
      } catch (eP) {}
    }

    function syncStaticChoice(ad) {
      if (!ad || ad.dead) return;
      if (!ad.group.isConnected) { destroyStaticChoice(ad); return; }
      if (scopeStaticMode()) { ad.lastActive = null; return; }
      var item = staticActiveItem(ad.group);
      if (!item) return;
      if (ad.inputPending) {
        ad.inputPending = false;
        if (item !== ad.lastActive) {
          ad.lastActive = item;
          pulseStaticChoice(ad, item);
        }
      } else {
        ad.lastActive = item;
      }
    }

    function scheduleStaticChoice(ad) {
      if (!ad || ad.dead || ad.raf) return;
      ad.raf = scopeRequestFrame(function () {
        ad.raf = 0;
        if (!ad.dead) syncStaticChoice(ad);
      });
    }

    function createStaticChoice(group) {
      var ad = {
        group: group, dead: false, raf: 0, inputPending: false,
        lastActive: null, mo: null, listeners: [], effect: null
      };
      var markInput = function (ev) {
        if (ev && ev.type === 'keydown') {
          var k = ev.key;
          if (!(k === 'ArrowLeft' || k === 'ArrowRight' || k === 'ArrowUp' ||
              k === 'ArrowDown' || k === 'Home' || k === 'End' ||
              k === 'Enter' || k === ' ')) return;
        }
        ad.inputPending = true;
        scheduleStaticChoice(ad);
      };
      try { group.addEventListener('click', markInput, true); } catch (eC) {}
      try { group.addEventListener('keydown', markInput, true); } catch (eK) {}
      ad.listeners.push([group, 'click', markInput, true]);
      ad.listeners.push([group, 'keydown', markInput, true]);
      if (typeof MutationObserver === 'function') {
        ad.mo = new MutationObserver(function () { scheduleStaticChoice(ad); });
        try {
          ad.mo.observe(group, {
            childList: true, subtree: true, characterData: true,
            attributes: true,
            attributeFilter: ['class', 'aria-selected', 'aria-checked',
              'aria-pressed', 'disabled', 'hidden', 'data-active-filter']
          });
        } catch (eMo) {}
      }
      staticChoices.set(group, ad);
      choiceOwners.set(group, { kind: 'static', el: group, adapter: ad });
      syncStaticChoice(ad);
      return ad;
    }

    function destroyStaticChoice(ad) {
      if (!ad || ad.dead) return;
      ad.dead = true;
      if (ad.raf) { scopeCancelFrame(ad.raf); ad.raf = 0; }
      if (ad.mo) { try { ad.mo.disconnect(); } catch (e0) {} ad.mo = null; }
      for (var i = 0; i < ad.listeners.length; i++) {
        var l = ad.listeners[i];
        try { l[0].removeEventListener(l[1], l[2], l[3]); } catch (e2) {}
      }
      ad.listeners = [];
      if (ad.effect) { destroyFxLayer(ad.effect); ad.effect = null; }
      if (staticChoices.get(ad.group) === ad) staticChoices.delete(ad.group);
      var owner = choiceOwners.get(ad.group);
      if (owner && owner.adapter === ad) choiceOwners.delete(ad.group);
    }

    // ── list/choice discovery and lifecycle ────────────────────────────────
    function passiveListSpecs() {
      return [
        {
          id: 'oversight', mode: 'dropdown',
          panelSelector: '.oversight-mobile-panel, #oversight-mobile-panel',
          triggerSelector: '.oversight-mobile-trigger',
          rowSelector: '.oversight-mobile-option',
          key: function (row) {
            var k = row.getAttribute('data-oversight-key') ||
              row.getAttribute('data-fx-key');
            return k != null ? k : String(row.textContent || '').trim();
          }
        },
        {
          id: 'palette', mode: 'dropdown',
          panelSelector: '.palette-list', triggerSelector: '#palette-input',
          rowSelector: '.palette-row',
          key: function (row) { return row.getAttribute('data-palette-item'); }
        },
        {
          id: 'roles', mode: 'selection',
          panelSelector: '[data-roles-list]', triggerSelector: null,
          rowSelector: '.roles-item',
          key: function (row) {
            var n = row.querySelector && row.querySelector('.roles-item__name');
            return row.getAttribute('data-roles-key') ||
              String((n && n.textContent) || row.textContent || '').trim();
          }
        },
        {
          id: 'memorySearch', mode: 'dropdown',
          panelSelector: '[data-cog-search-panel]', triggerSelector: '[data-cog-omni-input]',
          rowSelector: '.cog-omni__row',
          key: function (row) {
            return row.getAttribute('data-cog-omni-item') || row.id ||
              String(row.textContent || '').trim().slice(0, 80);
          }
        },
        {
          id: 'memoryResults', mode: 'dropdown',
          panelSelector: '[data-cog-search-list]', triggerSelector: null,
          rowSelector: '.cog-search-results__item',
          key: function (row) {
            return row.getAttribute('data-cog-search-item') ||
              String(row.textContent || '').trim().slice(0, 80);
          }
        }
      ];
    }

    function matchesSelector(el, selector) {
      if (!el || !selector || !el.matches) return false;
      try { return el.matches(selector); } catch (e) { return false; }
    }

    function findListSpec(el) {
      var specs = passiveListSpecs();
      for (var i = 0; i < specs.length; i++) {
        if (matchesSelector(el, specs[i].panelSelector)) return specs[i];
      }
      return null;
    }

    function findTriggerSpec(el) {
      var specs = passiveListSpecs();
      for (var i = 0; i < specs.length; i++) {
        if (specs[i].triggerSelector && matchesSelector(el, specs[i].triggerSelector)) {
          return specs[i];
        }
      }
      return null;
    }

    function panelForSpec(spec, trigger) {
      if (trigger && trigger.getAttribute) {
        var controls = trigger.getAttribute('aria-controls');
        if (controls) {
          var ids = String(controls).trim().split(/\s+/);
          for (var i = 0; i < ids.length; i++) {
            try {
              var byId = document.getElementById(ids[i]);
              if (byId) return byId;
            } catch (e0) {}
          }
        }
      }
      try {
        var panels = document.querySelectorAll(spec.panelSelector);
        for (var j = 0; j < panels.length; j++) {
          if (panels[j].isConnected) return panels[j];
        }
      } catch (e1) {}
      return null;
    }

    function triggerForSpec(spec, panel) {
      if (panel && panel.id) {
        try {
          var byControls = document.querySelector(
            '[aria-controls~="' + String(panel.id).replace(/"/g, '\\"') + '"]');
          if (byControls) return byControls;
        } catch (e0) {}
      }
      if (spec.triggerSelector) {
        try {
          var candidates = document.querySelectorAll(spec.triggerSelector);
          for (var i = 0; i < candidates.length; i++) {
            var c = candidates[i];
            if (!c.isConnected) continue;
            if (!panel || !panel.id) return c;
            var ctrl = c.getAttribute && c.getAttribute('aria-controls');
            if (ctrl && ctrl.indexOf(panel.id) >= 0) return c;
            // Fallback for markup without aria-controls (e.g. legacy palette).
            if (spec.id === 'palette' && panel.closest && panel.closest('.palette-root')) return c;
          }
        } catch (e1) {}
      }
      return null;
    }

    function fallbackListSpec(panel, trigger) {
      return {
        id: 'generic',
        mode: trigger ? 'dropdown' : 'selection',
        panelSelector: null, triggerSelector: null,
        rowSelector: '[role="option"], button, li.cog-omni__row',
        key: function (row, index) {
          return row.getAttribute('data-fx-key') || row.id ||
            String(row.textContent || '').trim().slice(0, 80) || ('row_' + index);
        }
      };
    }

    function isScopeOwnedElement(el) {
      if (!el || !el.closest) return false;
      try {
        return !!(el.closest('.scope-wrap, #scope-panel') ||
          matchesSelector(el, '.scope-trigger, #scope-panel, .scope-panel'));
      } catch (e) { return false; }
    }

    function isStaticChoiceCandidate(el) {
      if (!el || el.tagName === 'SELECT') return false;
      if (matchesSelector(el, '.cui-ps, [data-fx-portal], .nc-native-select-root')) return false;
      if (matchesSelector(el, '[role="listbox"], [role="combobox"], [aria-haspopup="listbox"]')) return false;
      return matchesSelector(el,
        '[role="radiogroup"], [role="tablist"], .module-filters, .model-tasks__filter, .shop-mode-picker, [data-fx-choice]');
    }

    function syncChoiceRegistry() {
      if (destroyed) return;
      // scope is owned once by its dedicated passive adapter
      var scopeWrap = document.querySelector ? document.querySelector('.scope-wrap') : null;
      var scopePanel = document.querySelector ? document.querySelector('#scope-panel') : null;
      var scopeKey = scopeWrap || scopePanel;
      if (scopeKey) {
        if (!choiceOwners.has(scopeKey)) {
          choiceOwners.set(scopeKey, { kind: 'scope', el: scopeKey, panel: scopePanel });
        }
      }
      var list = [];
      try { list = choiceCandidates(document); } catch (eC) { list = []; }
      for (var i = 0; i < list.length; i++) {
        var el = list[i];
        if (!el || !el.isConnected) continue;
        if (el.tagName === 'SELECT') {
          attach(el);
          if (records.has(el) && !choiceOwners.has(el)) {
            choiceOwners.set(el, { kind: 'select', el: el });
          }
          continue;
        }
        if (isScopeOwnedElement(el)) {
          continue;
        }
        var panelSpec = findListSpec(el);
        if (panelSpec) {
          var p = el;
          var trig = triggerForSpec(panelSpec, p);
          if (!listAdapters.has(p)) createListAdapter(p, panelSpec, trig);
          else {
            if (trig) assignListTrigger(listAdapters.get(p), trig);
            scheduleListAdapter(listAdapters.get(p));
          }
          continue;
        }
        var trigSpec = findTriggerSpec(el);
        if (trigSpec) {
          var panel = panelForSpec(trigSpec, el);
          if (panel && !isScopeOwnedElement(panel)) {
            if (!listAdapters.has(panel)) createListAdapter(panel, trigSpec, el);
            else if (el) assignListTrigger(listAdapters.get(panel), el);
          } else if (!choiceOwners.has(el)) {
            choiceOwners.set(el, { kind: 'trigger', el: el, trigger: el, panel: null });
          }
          continue;
        }
        if (matchesSelector(el, '[role="combobox"], [aria-haspopup="listbox"]')) {
          var cpanel = null;
          var ctrl = el.getAttribute && el.getAttribute('aria-controls');
          if (ctrl) {
            var cids = String(ctrl).trim().split(/\s+/);
            for (var ci = 0; ci < cids.length; ci++) {
              try {
                var cp = document.getElementById(cids[ci]);
                if (cp && cp.isConnected) { cpanel = cp; break; }
              } catch (eCi) {}
            }
          }
          if (cpanel && !isScopeOwnedElement(cpanel)) {
            var cSpec = findListSpec(cpanel) || fallbackListSpec(cpanel, el);
            if (!listAdapters.has(cpanel)) createListAdapter(cpanel, cSpec, el);
            else if (el) assignListTrigger(listAdapters.get(cpanel), el);
          } else if (!choiceOwners.has(el)) {
            choiceOwners.set(el, { kind: 'trigger', el: el, trigger: el, panel: null });
          }
          continue;
        }
        if (matchesSelector(el, '[role="listbox"]')) {
          if (!listAdapters.has(el)) {
            var lspec = fallbackListSpec(el, null);
            createListAdapter(el, lspec, null);
          }
          continue;
        }
        if (isStaticChoiceCandidate(el)) {
          if (!staticChoices.has(el)) createStaticChoice(el);
          else scheduleStaticChoice(staticChoices.get(el));
        }
      }
      // Remove adapters whose host disappeared.
      listAdapters.forEach(function (ad, panel) {
        if (!panel.isConnected) destroyListAdapter(ad);
      });
      staticChoices.forEach(function (ad, group) {
        if (!group.isConnected) destroyStaticChoice(ad);
      });
      choiceOwners.forEach(function (owner, ownerEl) {
        if (!ownerEl || !ownerEl.isConnected) {
          if (owner && owner.adapter) {
            if (owner.kind === 'list') destroyListAdapter(owner.adapter);
            else if (owner.kind === 'static') destroyStaticChoice(owner.adapter);
          }
          choiceOwners.delete(ownerEl);
        } else if (owner && owner.kind === 'scope' && !scopeKey) {
          choiceOwners.delete(ownerEl);
        }
      });
    }

    function cleanupChoiceNodesIn(node) {
      if (!node || node.nodeType !== 1) return;
      listAdapters.forEach(function (ad, panel) {
        if (panel === node || (node.contains && node.contains(panel))) destroyListAdapter(ad);
      });
      staticChoices.forEach(function (ad, group) {
        if (group === node || (node.contains && node.contains(group))) destroyStaticChoice(ad);
      });
    }

    function destroyAllChoices() {
      listAdapters.forEach(function (ad) { destroyListAdapter(ad); });
      staticChoices.forEach(function (ad) { destroyStaticChoice(ad); });
      listAdapters.clear();
      staticChoices.clear();
      choiceOwners.clear();
      try {
        var stale = document.querySelectorAll('[data-fx-portal]');
        for (var i = 0; i < stale.length; i++) {
          if (stale[i].parentNode) stale[i].parentNode.removeChild(stale[i]);
        }
      } catch (eClean) {}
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
      syncChoiceRegistry();
    }

    function nodeHasSelect(node) {
      if (!node || node.nodeType !== 1) return false;
      if (node.tagName === 'SELECT') return true;
      return !!(node.querySelector && node.querySelector('select'));
    }
    function nodeHasChoice(node) {
      if (!node || node.nodeType !== 1) return false;
      try {
        if (node.matches && node.matches(CHOICES)) return true;
        return !!(node.querySelector && node.querySelector(CHOICES));
      } catch (e) { return false; }
    }
    function syncSelectsInNode(node) {
      if (!node || node.nodeType !== 1) return;
      if (node.tagName === 'SELECT') {
        var r0 = records.get(node);
        if (r0) syncContent(r0);
        return;
      }
      if (!node.querySelectorAll) return;
      var list = node.querySelectorAll('select');
      for (var i = 0; i < list.length; i++) {
        var rec = records.get(list[i]);
        if (rec) syncContent(rec);
      }
    }
    function eachSelectIn(node, fn) {
      if (!node || node.nodeType !== 1) return;
      if (node.tagName === 'SELECT') { fn(node); return; }
      if (!node.querySelectorAll) return;
      var list = node.querySelectorAll('select');
      for (var i = 0; i < list.length; i++) fn(list[i]);
    }
    function isScopeNode(node) {
      if (!node || node.nodeType !== 1) return false;
      var cls = String(node.className || '');
      if (cls.indexOf('scope-wrap') >= 0 || cls.indexOf('scope-panel') >= 0) return true;
      if (node.id === 'scope-panel') return true;
      if (node.querySelector) {
        return !!node.querySelector('.scope-wrap, #scope-panel, .scope-trigger');
      }
      return false;
    }
    function inScopeEffect(node) {
      if (!node) return false;
      try {
        var el = node.nodeType === 1 ? node : node.parentNode;
        if (el && el.closest && el.closest(
          '.nc-scope-select-effect, [data-fx-portal], .nc-native-select-root, .cui-ps')) return true;
        if (el && el.matches && el.matches(
          '.nc-scope-select-effect, [data-fx-portal], .nc-native-select-root, .cui-ps')) return true;
      } catch (e) {}
      return false;
    }
    function isScopeSelfOrInside(node) {
      if (!node || node.nodeType !== 1) return false;
      if (node.id === 'scope-panel') return true;
      try {
        if (node.classList && (node.classList.contains('scope-wrap') ||
            node.classList.contains('scope-panel') ||
            node.classList.contains('scope-trigger'))) return true;
        if (node.closest && node.closest('.scope-wrap, #scope-panel')) return true;
      } catch (e) {}
      return false;
    }
    function isScopeRelated(node) {
      if (!node) return false;
      if (isScopeSelfOrInside(node)) return true;
      if (isScopeNode(node)) return true;
      return false;
    }
    function processMutations(mutations) {
      if (destroyed) return;
      var added = [];
      var scopeChanged = false;
      var choicesChanged = false;
      var fullRescan = false;
      for (var i = 0; i < mutations.length; i++) {
        var m = mutations[i];
        if (m.type === 'attributes') {
          // data-quality/reduced changes only affect existing static menus.
          var an = m.attributeName;
          if (inScopeEffect(m.target)) continue;
          if (an === 'data-quality' || an === 'data-reduced') {
            scopeChanged = true;
            syncSelectsInNode(m.target);
            if (m.target && m.target.querySelector && nodeHasChoice(m.target)) choicesChanged = true;
          } else if (an === 'class' || an === 'hidden' || an === 'style') {
            if (isScopeSelfOrInside(m.target)) scopeChanged = true;
            syncSelectsInNode(m.target);
            if (nodeHasChoice(m.target)) choicesChanged = true;
          } else if (isScopeSelfOrInside(m.target)) {
            scopeChanged = true;
          }
          continue;
        }
        if (m.type !== 'childList') continue;
        if (inScopeEffect(m.target)) continue;
        if (m.target === document.body || m.target === document.documentElement ||
            (m.target && m.target.id === 'app')) {
          fullRescan = true;
        }
        if (isScopeRelated(m.target)) scopeChanged = true;
        if (nodeHasChoice(m.target)) choicesChanged = true;
        for (var r = 0; r < m.removedNodes.length; r++) {
          var rem = m.removedNodes[r];
          if (!rem || inScopeEffect(rem)) continue;
          if (rem.nodeType === 1) {
            eachSelectIn(rem, function (sel) {
              var rec = records.get(sel);
              if (rec) destroyRecord(rec);
            });
            cleanupChoiceNodesIn(rem);
            if (nodeHasChoice(rem)) choicesChanged = true;
            if (isScopeRelated(rem)) scopeChanged = true;
          }
        }
        for (var a = 0; a < m.addedNodes.length; a++) {
          var add = m.addedNodes[a];
          if (!add || add.nodeType !== 1 || inScopeEffect(add)) continue;
          if (isScopeRelated(add)) scopeChanged = true;
          if (nodeHasSelect(add)) added.push(add);
          if (nodeHasChoice(add)) choicesChanged = true;
        }
      }
      if (fullRescan) { scheduleScan(); return; }
      for (var j = 0; j < added.length; j++) eachSelectIn(added[j], function (sel) { attach(sel); });
      // Drop detached records after parent removal without full scan.
      records.forEach(function (rec) {
        if (!rec.sel.isConnected) destroyRecord(rec);
      });
      if (scopeChanged) syncScopeEffect();
      if (choicesChanged) scheduleScan();
    }
    var globalMO = new MutationObserver(processMutations);
    try {
      globalMO.observe(document.body, {
        childList: true, subtree: true,
        attributes: true,
        attributeFilter: ['class', 'hidden', 'style', 'data-quality', 'data-reduced']
      });
    } catch (e) {}

    scopeRouteHandler = function () {
      if (!destroyed && scopeEffect) destroyScopeEffect();
    };
    try { window.addEventListener('hashchange', scopeRouteHandler); } catch (eRH) {}
    try { window.addEventListener('popstate', scopeRouteHandler); } catch (eRP) {}
    document.addEventListener('click', onDocClickCapture, true);
    document.addEventListener('reset', onDocReset, true);
    // ── ordinary button pixel impulse (short, local, upstream particle look) ──
    // Purely decorative and passive: listeners never preventDefault/stopPropagation
    // and never invoke API or product actions; native click runs once as before.
    var buttonBursts = [];
    var buttonRaf = 0;
    function effectsDisabledNow() {
      try {
        var shell = document.querySelector('.app-shell');
        if (shell && (shell.getAttribute('data-quality') === 'off' ||
            shell.getAttribute('data-reduced') === '1')) return true;
        if (root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches) return true;
      } catch (e) {}
      return false;
    }
    function buttonEligible(t) {
      if (!t || !t.closest) return null;
      if (effectsDisabledNow()) return null;
      var el = t.closest('button, [role="button"], .btn-accent, .btn-ghost, .btn-danger');
      if (!el) return null;
      if (el.disabled || el.getAttribute('aria-disabled') === 'true') return null;
      if (el.closest('.cui-ps-host, .cui-ps-trigger, .cui-ps-stage, .nc-native-select-root, .palette-row')) return null;
      if (el.hasAttribute('data-no-impulse')) return null;
      var tag = String(el.tagName || '').toUpperCase();
      if (tag !== 'BUTTON' && el.getAttribute('role') !== 'button') return null;
      return el;
    }
    function spawnButtonBurst(el, clientX, clientY, keyTriggered) {
      if (!el || !el.isConnected || effectsDisabledNow()) return;
      if (el.getBoundingClientRect().width < 8) return;
      // One burst per control at a time (rapid clicks retrigger, not stack).
      for (var i = buttonBursts.length - 1; i >= 0; i--) {
        if (buttonBursts[i].el === el) {
          buttonBursts[i].alive = false;
          if (buttonBursts[i].cv.parentNode) buttonBursts[i].cv.parentNode.removeChild(buttonBursts[i].cv);
          buttonBursts.splice(i, 1);
        }
      }
      var r = el.getBoundingClientRect();
      if (r.width < 8 || r.height < 8) return;
      var dpr = Math.min(1.5, root.devicePixelRatio || 1);
      var cv = document.createElement('canvas');
      cv.className = 'nc-btn-impulse';
      cv.setAttribute('aria-hidden', 'true');
      cv.style.cssText = 'position:fixed;left:' + Math.round(r.left) + 'px;top:' +
        Math.round(r.top) + 'px;width:' + Math.round(r.width) + 'px;height:' +
        Math.round(r.height) + 'px;pointer-events:none;z-index:60;';
      cv.width = Math.max(2, Math.round(r.width * dpr));
      cv.height = Math.max(2, Math.round(r.height * dpr));
      document.body.appendChild(cv);
      var ctx = cv.getContext('2d');
      var accent = '#a9c6ff';
      try {
        var cs = getComputedStyle(el);
        var col = cs.borderColor || cs.color;
        if (col && col !== 'rgba(0, 0, 0, 0)' && col !== 'transparent') accent = col;
      } catch (e0) {}
      var ox = keyTriggered || clientX == null ? r.width * 0.5 : clientX - r.left;
      var oy = keyTriggered || clientY == null ? r.height * 0.5 : clientY - r.top;
      var count = Math.max(10, Math.min(26, Math.round(r.width / 14)));
      var parts = [];
      for (var p = 0; p < count; p++) {
        var ang = (p / count) * Math.PI * 2 + Math.random() * 0.6;
        var sp = 0.6 + Math.random() * 1.4;
        parts.push({
          x: ox + (Math.random() - 0.5) * 6,
          y: oy + (Math.random() - 0.5) * 6,
          vx: Math.cos(ang) * sp * 42,
          vy: Math.sin(ang) * sp * 26,
          size: Math.random() > 0.6 ? 3 : 2,
          life: 0.75 + Math.random() * 0.25
        });
      }
      buttonBursts.push({ el: el, cv: cv, ctx: ctx, dpr: dpr, parts: parts,
        born: performance.now(), alive: true, accent: accent,
        w: r.width, h: r.height });
      if (!buttonRaf) buttonRaf = requestAnimationFrame(stepButtonBursts);
    }
    function stepButtonBursts(now) {
      buttonRaf = 0;
      if (destroyed) return;
      for (var i = buttonBursts.length - 1; i >= 0; i--) {
        var b = buttonBursts[i];
        if (!b.alive) { buttonBursts.splice(i, 1); continue; }
        var age = (now - b.born) / 200;
        if (age >= 1 || !b.el.isConnected) {
          b.alive = false;
          if (b.cv.parentNode) b.cv.parentNode.removeChild(b.cv);
          buttonBursts.splice(i, 1);
          continue;
        }
        // Follow the button only while it stays in place; otherwise cancel.
        var r = b.el.getBoundingClientRect();
        b.cv.style.left = Math.round(r.left) + 'px';
        b.cv.style.top = Math.round(r.top) + 'px';
        var ctx = b.ctx;
        ctx.setTransform(b.dpr, 0, 0, b.dpr, 0, 0);
        ctx.clearRect(0, 0, b.w, b.h);
        var alpha = Math.max(0, 1 - age);
        ctx.fillStyle = b.accent;
        for (var j = 0; j < b.parts.length; j++) {
          var p = b.parts[j];
          var t = age * 0.16;
          var x = p.x + p.vx * t;
          var y = p.y + p.vy * t;
          if (x < -2 || x > b.w + 2 || y < -2 || y > b.h + 2) continue;
          ctx.globalAlpha = alpha * p.life;
          var s = p.size * (0.6 + 0.6 * alpha);
          ctx.fillRect(Math.round(x), Math.round(y), Math.max(1, Math.round(s)), Math.max(1, Math.round(s)));
        }
        ctx.globalAlpha = 1;
        var maxAge = 0;
        for (var k = 0; k < b.parts.length; k++) if (b.parts[k].life > maxAge) maxAge = b.parts[k].life;
        // end slightly after alpha reaches zero
        if (age >= 1.15) {
          b.alive = false;
          if (b.cv.parentNode) b.cv.parentNode.removeChild(b.cv);
          buttonBursts.splice(i, 1);
        }
      }
      if (buttonBursts.length) buttonRaf = requestAnimationFrame(stepButtonBursts);
    }
    buttonBursts = [];
    function onButtonPointerDown(event) {
      if (event.button !== 0 && event.pointerType === 'mouse') return;
      var el = buttonEligible(event.target);
      if (!el) return;
      spawnButtonBurst(el, event.clientX, event.clientY, false);
    }
    function onButtonKeyDown(event) {
      if (event.repeat) return;
      var k = event.key;
      if (k !== 'Enter' && k !== ' ') return;
      var el = buttonEligible(event.target);
      if (!el) return;
      spawnButtonBurst(el, null, null, true);
    }
    document.addEventListener('pointerdown', onButtonPointerDown, { passive: true, capture: true });
    document.addEventListener('keydown', onButtonKeyDown, { passive: true, capture: true });
    var baseDestroyAll = destroyAll;
    destroyAll = function () {
      destroyButtonBursts();
      document.removeEventListener('pointerdown', onButtonPointerDown, true);
      document.removeEventListener('keydown', onButtonKeyDown, true);
      baseDestroyAll();
    };
    function destroyButtonBursts() {
      if (buttonRaf) { cancelAnimationFrame(buttonRaf); buttonRaf = 0; }
      for (var bi = 0; bi < buttonBursts.length; bi++) {
        var b = buttonBursts[bi];
        if (b.cv && b.cv.parentNode) b.cv.parentNode.removeChild(b.cv);
      }
      buttonBursts = [];
    }

    selectEnhancer = {
      scan: scan,
      destroy: destroyAll,
      records: records,
      choiceOwners: choiceOwners,
      listAdapters: listAdapters,
      staticChoices: staticChoices,
      choiceCandidates: choiceCandidates,
      CHOICES: CHOICES,
      syncAll: syncAllContent,
      spawnButtonBurst: spawnButtonBurst
    };
    scan();
    return selectEnhancer;
  }

  root.__NeuralConsole = {
    frame: NeuralFrame,
    select: NeuralSelect,
    ascii: NeuralAscii,
    enhanceSelects: enhanceSelects,
    choiceCandidates: choiceCandidates,
    CHOICES: CHOICES
  };
})(typeof window === 'undefined' ? globalThis : window);
