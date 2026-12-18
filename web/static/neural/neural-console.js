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
  // truth (v-model, @change, :value, disabled, options, optgroups) and
  // overlays the original Canvas UI ParticleSelect trigger/menu on its exact
  // box. Trigger animation never mutates the model; only a real pick sets
  // the native value and dispatches native input/change events.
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
    var layoutFrame = 0;
    var scanFrame = 0;
    var sharedRO = typeof ResizeObserver === 'function'
      ? new ResizeObserver(function () { scheduleLayout(); }) : null;
    var sharedIO = typeof IntersectionObserver === 'function'
      ? new IntersectionObserver(function () { scheduleLayout(); }) : null;
    var scopeEffect = null;
    var scopeEffectOpen = false;
    var scopeEffectTrigger = null;

    function textOf(el) {
      return String((el && el.textContent) || '').replace(/\s+/g, ' ').trim();
    }

    function deriveLabel(sel) {
      var aria = sel.getAttribute('aria-label');
      if (aria) return String(aria).trim();
      if (sel.id) {
        try {
          var lab = document.querySelector('label[for="' +
            String(sel.id).replace(/"/g, '\\"') + '"]');
          if (lab) {
            var lt = textOf(lab);
            if (lt) return lt;
          }
        } catch (e) {}
      }
      var wrap = sel.closest ? sel.closest('label') : null;
      if (wrap) {
        var copy = wrap.cloneNode(true);
        var innerSelects = copy.querySelectorAll ? copy.querySelectorAll('select') : [];
        for (var i = 0; i < innerSelects.length; i++) {
          if (innerSelects[i].parentNode) innerSelects[i].parentNode.removeChild(innerSelects[i]);
        }
        var wt = textOf(copy);
        if (wt) return wt;
      }
      return String(sel.getAttribute('title') || '').trim();
    }

    function readItems(sel) {
      var out = [];
      var opts = sel.options || [];
      for (var i = 0; i < opts.length; i++) {
        var o = opts[i];
        if (!o || o.hidden) continue;
        var val = String(o.value);
        var label = String(o.label || o.textContent || val).replace(/\s+/g, ' ').trim();
        var group = o.parentNode && o.parentNode.tagName === 'OPTGROUP'
          ? String(o.parentNode.label || '').replace(/\s+/g, ' ').trim() : '';
        if (!label) label = val;
        out.push({
          value: val,
          label: label,
          disabled: !!o.disabled,
          group: group
        });
      }
      return out;
    }

    function activeValue(sel, items) {
      var v = sel.value == null ? '' : String(sel.value);
      for (var i = 0; i < items.length; i++) {
        if (items[i].value === v) return v;
      }
      if (items.length && sel.selectedIndex < 0) return null;
      return v && items.some(function (it) { return it.value === v; }) ? v : null;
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
      var changed = String(sel.value) !== String(match.value);
      if (changed) {
        sel.value = match.value;
        try { sel.dispatchEvent(new Event('input', { bubbles: true })); } catch (e) {}
        try { sel.dispatchEvent(new Event('change', { bubbles: true })); } catch (e2) {}
      }
      syncContent(rec);
    }

    function syncContent(rec) {
      if (!rec || rec.dead) return;
      var sel = rec.sel;
      if (!sel.isConnected) { destroyRecord(rec); return; }
      var items = readItems(sel);
      var key = items.map(function (it) {
        return it.value + '\u0001' + it.label + '\u0001' + (it.disabled ? 1 : 0);
      }).join('\u0002');
      var value = activeValue(sel, items);
      var label = deriveLabel(sel);
      var disabled = !!sel.disabled;
      var invalid = sel.getAttribute('aria-invalid') === 'true'
        || (sel.classList && sel.classList.contains('is-invalid'));
      if (key !== rec.itemsKey || value !== rec.lastValue ||
          label !== rec.lastLabel || disabled !== rec.lastDisabled ||
          invalid !== rec.lastInvalid) {
        rec.itemsKey = key;
        rec.lastValue = value;
        rec.lastLabel = label;
        rec.lastDisabled = disabled;
        rec.lastInvalid = invalid;
        rec.root.setAttribute('data-disabled', disabled ? '1' : '0');
        rec.root.setAttribute('data-invalid', invalid ? '1' : '0');
        var opts = {
          items: items.map(function (it) {
            return { value: it.value, label: it.label, disabled: it.disabled };
          }),
          value: value,
          ariaLabel: label || 'Выбор значения',
          disabled: disabled,
          placeholder: 'Не выбрано'
        };
        try { rec.instance.setOptions(opts); } catch (e) {}
      }
    }

    function visibleBox(sel) {
      var r = sel.getBoundingClientRect();
      if (!r || r.width < 2 || r.height < 2) return null;
      var cs;
      try { cs = getComputedStyle(sel); } catch (e) {}
      if (cs && (cs.visibility === 'hidden' || cs.display === 'none')) return null;
      var left = r.left, top = r.top, right = r.right, bottom = r.bottom;
      var p = sel.parentElement;
      while (p && p.nodeType === 1 && p !== document.body) {
        var ps;
        try { ps = getComputedStyle(p); } catch (e2) {}
        if (ps && (/(hidden|auto|scroll|clip)/.test(ps.overflow + ' ' +
            ps.overflowX + ' ' + ps.overflowY))) {
          var pr = p.getBoundingClientRect();
          left = Math.max(left, pr.left);
          top = Math.max(top, pr.top);
          right = Math.min(right, pr.right);
          bottom = Math.min(bottom, pr.bottom);
        }
        p = p.parentElement;
      }
      var vw = window.innerWidth || document.documentElement.clientWidth || 0;
      var vh = window.innerHeight || document.documentElement.clientHeight || 0;
      if (vw && vh) {
        left = Math.max(left, 0);
        top = Math.max(top, 0);
        right = Math.min(right, vw);
        bottom = Math.min(bottom, vh);
      }
      if (right - left < 2 || bottom - top < 2) return null;
      return {
        fullLeft: r.left, fullTop: r.top,
        width: r.width, height: r.height,
        clipLeft: Math.max(0, r.left - left),
        clipTop: Math.max(0, r.top - top),
        clipRight: Math.max(0, right - r.right),
        clipBottom: Math.max(0, bottom - r.bottom)
      };
    }

    function syncLayout(rec) {
      if (!rec || rec.dead) return;
      var sel = rec.sel;
      if (!sel.isConnected) { destroyRecord(rec); return; }
      var box = visibleBox(sel);
      if (!box) {
        rec.root.style.display = 'none';
        return;
      }
      rec.root.style.display = 'block';
      rec.root.style.left = Math.round(box.fullLeft) + 'px';
      rec.root.style.top = Math.round(box.fullTop) + 'px';
      rec.root.style.width = Math.round(box.width) + 'px';
      rec.root.style.height = Math.round(box.height) + 'px';
      if (rec.trigger) {
        var clipped = box.clipLeft > 0.5 || box.clipTop > 0.5 ||
          box.clipRight > 0.5 || box.clipBottom > 0.5;
        rec.trigger.style.clipPath = clipped
          ? ('inset(' + Math.round(box.clipTop) + 'px ' +
             Math.round(box.clipRight) + 'px ' +
             Math.round(box.clipBottom) + 'px ' +
             Math.round(box.clipLeft) + 'px)')
          : '';
      }
    }

    function syncAllLayout() {
      records.forEach(function (rec) { syncLayout(rec); });
    }

    function scheduleLayout() {
      if (layoutFrame || destroyed) return;
      layoutFrame = requestAnimationFrame(function () {
        layoutFrame = 0;
        if (!destroyed) syncAllLayout();
      });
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
      if (rec.ro) { try { rec.ro.disconnect(); } catch (e2) {} }
      if (sharedRO) { try { sharedRO.unobserve(rec.sel); } catch (e3) {} }
      if (sharedIO) { try { sharedIO.unobserve(rec.sel); } catch (e4) {} }
      try { rec.sel.removeEventListener('change', rec.onNative); } catch (e5) {}
      try { rec.sel.removeEventListener('input', rec.onNative); } catch (e6) {}
      try { if (rec.instance) rec.instance.destroy(); } catch (e7) {}
      try { if (rec.root && rec.root.parentNode) rec.root.parentNode.removeChild(rec.root); } catch (e8) {}
      try { rec.sel.classList.remove('nc-native-select-hidden'); } catch (e9) {}
      try { rec.sel.removeAttribute('aria-hidden'); } catch (e10) {}
      try { rec.sel.removeAttribute('tabindex'); } catch (e11) {}
      records.delete(rec.sel);
    }

    function destroyAll() {
      destroyed = true;
      if (layoutFrame) cancelAnimationFrame(layoutFrame);
      if (scanFrame) cancelAnimationFrame(scanFrame);
      document.removeEventListener('scroll', scheduleLayout, true);
      window.removeEventListener('resize', scheduleLayout);
      document.removeEventListener('click', scheduleLayout, true);
      if (globalMO) globalMO.disconnect();
      if (sharedRO) sharedRO.disconnect();
      if (sharedIO) sharedIO.disconnect();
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

    function attach(sel) {
      if (isSkipped(sel) || records.has(sel)) return;
      if (sel.hasAttribute('data-neural-select-enhanced')) return;
      sel.setAttribute('data-neural-select-enhanced', '1');
      var root = document.createElement('div');
      root.className = 'nc-native-select-root nc-select';
      root.setAttribute('data-neural-native-select', '');
      root.style.display = 'none';
      document.body.appendChild(root);
      var instance = null;
      var initItems = readItems(sel);
      var initValue = activeValue(sel, initItems);
      try {
        instance = window.NeuralVendor.createParticleSelect({ root: root }, {
          items: initItems.map(function (it) {
            return { value: it.value, label: it.label, disabled: it.disabled };
          }),
          value: initValue,
          label: '',
          placeholder: 'Не выбрано',
          ariaLabel: deriveLabel(sel) || 'Выбор значения',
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
        });
      } catch (err) { instance = null; }
      if (!instance) {
        if (root.parentNode) root.parentNode.removeChild(root);
        sel.removeAttribute('data-neural-select-enhanced');
        return;
      }
      sel.classList.add('nc-native-select-hidden');
      sel.setAttribute('aria-hidden', 'true');
      sel.setAttribute('tabindex', '-1');
      var rec = {
        sel: sel, root: root, instance: instance, dead: false,
        trigger: root.querySelector('.cui-ps-trigger'),
        itemsKey: null, lastValue: '__init__', lastLabel: '__init__',
        lastDisabled: null, lastInvalid: null, mo: null, ro: null
      };
      rec.onNative = function () {
        syncContent(rec);
        syncLayout(rec);
      };
      sel.addEventListener('change', rec.onNative);
      sel.addEventListener('input', rec.onNative);
      root.addEventListener('pointerdown', function () {
        syncContent(rec); syncLayout(rec);
      }, true);
      root.addEventListener('pointerenter', function () {
        syncContent(rec); syncLayout(rec);
      }, true);
      root.addEventListener('focusin', function () {
        syncContent(rec); syncLayout(rec);
      }, true);
      root.addEventListener('keydown', function () {
        syncContent(rec); syncLayout(rec);
      }, true);
      if (typeof MutationObserver === 'function') {
        rec.mo = new MutationObserver(function () {
          syncContent(rec); syncLayout(rec);
        });
        rec.mo.observe(sel, {
          childList: true, subtree: true, characterData: true,
          attributes: true,
          attributeFilter: ['disabled', 'class', 'aria-label', 'aria-invalid',
            'style', 'hidden', 'title']
        });
      }
      if (sharedRO) { try { sharedRO.observe(sel); } catch (e) {} }
      if (sharedIO) { try { sharedIO.observe(sel); } catch (e2) {} }
      records.set(sel, rec);
      syncContent(rec);
      syncLayout(rec);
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
        var root = document.createElement('div');
        root.className = 'nc-scope-select-effect nc-select';
        root.setAttribute('aria-hidden', 'true');
        root.setAttribute('data-neural-scope-effect', '');
        wrap.appendChild(root);
        var inst = null;
        try {
          inst = window.NeuralVendor.createParticleSelect({ root: root }, {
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
          if (root.parentNode) root.parentNode.removeChild(root);
          return;
        }
        var pt = root.querySelector('.cui-ps-trigger');
        if (pt) { pt.setAttribute('tabindex', '-1'); pt.setAttribute('aria-hidden', 'true'); }
        scopeEffect = { root: root, instance: inst };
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
      scheduleLayout();
    }

    var globalMO = new MutationObserver(function (mutations) {
      var needScan = false;
      var needLayout = false;
      for (var i = 0; i < mutations.length; i++) {
        var m = mutations[i];
        if (m.type === 'childList') {
          needScan = true;
          needLayout = true;
          break;
        }
        if (m.type === 'attributes') { needLayout = true; }
      }
      if (needScan) scheduleScan();
      if (needLayout) scheduleLayout();
    });
    try {
      globalMO.observe(document.body, {
        childList: true, subtree: true,
        attributes: true, attributeFilter: ['class', 'hidden']
      });
    } catch (e) {}

    document.addEventListener('scroll', scheduleLayout, true);
    document.addEventListener('click', scheduleLayout, true);
    window.addEventListener('resize', scheduleLayout, { passive: true });
    if (window.visualViewport) {
      try {
        window.visualViewport.addEventListener('resize', scheduleLayout, { passive: true });
        window.visualViewport.addEventListener('scroll', scheduleLayout, { passive: true });
      } catch (e2) {}
    }
    selectEnhancer = { scan: scan, destroy: destroyAll, records: records };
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
