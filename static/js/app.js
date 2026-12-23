/* ==========================================================================
   Anime Awards 2026 — Site public & interactions partagées
   ========================================================================== */
(function () {
  'use strict';

  const prefersReducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ----- Toasts ------------------------------------------------------------ */
  const TOAST_ICONS = {
    success:
      '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.5 2.5 4.5-5"/></svg>',
    error:
      '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 2.5 20h19z"/><path d="M12 9v5"/><path d="M12 17h.01"/></svg>',
    warning:
      '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 2.5 20h19z"/><path d="M12 9v5"/><path d="M12 17h.01"/></svg>',
    info:
      '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v6"/><path d="M12 7.5h.01"/></svg>',
  };
  const CLOSE_ICON =
    '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';

  function normalizeToastType(type) {
    return ['success', 'error', 'warning', 'info'].includes(type) ? type : 'info';
  }

  function dismissToast(toast) {
    if (!toast || toast.dataset.leaving === '1') return;
    toast.dataset.leaving = '1';
    if (toast._timer) window.clearTimeout(toast._timer);
    toast.classList.add('is-leaving');
    window.setTimeout(() => toast.remove(), 280);
  }

  function armToast(toast, delay) {
    if (!toast) return;
    if (toast._timer) window.clearTimeout(toast._timer);
    toast._timer = window.setTimeout(() => dismissToast(toast), delay || 5500);
    toast.addEventListener('mouseenter', () => {
      if (toast._timer) window.clearTimeout(toast._timer);
    });
    toast.addEventListener('mouseleave', () => {
      if (toast.dataset.leaving !== '1') armToast(toast, 2500);
    });
  }

  function initToasts() {
    document.querySelectorAll('[data-toast]').forEach((toast) => {
      const closeBtn = toast.querySelector('[data-toast-close]');
      if (closeBtn) {
        closeBtn.addEventListener('click', (event) => {
          event.preventDefault();
          dismissToast(toast);
        });
      }
      armToast(toast, 5500);
    });
  }

  function getToastStack() {
    return (
      document.querySelector('[data-flash-stack]') ||
      document.querySelector('[data-toast-stack]') ||
      document.querySelector('.toast-stack')
    );
  }

  window.showToast = function showToast(message, type, options) {
    const opts = options || {};
    let stack = getToastStack();
    if (!stack) {
      stack = document.createElement('div');
      stack.className = 'toast-stack';
      stack.setAttribute('data-toast-stack', '');
      stack.setAttribute('aria-live', 'polite');
      document.body.appendChild(stack);
    }
    const kind = normalizeToastType(type);
    const toast = document.createElement('div');
    toast.className = 'toast toast--' + kind;
    toast.setAttribute('data-toast', '');
    toast.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    toast.innerHTML =
      (TOAST_ICONS[kind] || TOAST_ICONS.info) +
      '<div class="toast__content"></div>' +
      '<button class="toast__close" type="button" data-toast-close aria-label="Fermer la notification">' +
      CLOSE_ICON +
      '</button>';
    toast.querySelector('.toast__content').textContent = message || '';
    stack.appendChild(toast);

    const closeBtn = toast.querySelector('[data-toast-close]');
    if (closeBtn) {
      closeBtn.addEventListener('click', (event) => {
        event.preventDefault();
        dismissToast(toast);
      });
    }
    armToast(toast, opts.duration || 5000);
    // Keep the stack readable when many toasts are queued.
    while (stack.children.length > 4) {
      stack.removeChild(stack.firstElementChild);
    }
    return toast;
  };

  /* ----- Mobile drawer (public header) ------------------------------------ */
  function initMobileDrawer() {
    const toggle = document.querySelector('[data-menu-toggle]');
    const drawer = document.querySelector('[data-mobile-menu]');
    if (!toggle || !drawer) return;

    function setOpen(open) {
      drawer.classList.toggle('is-open', open);
      drawer.setAttribute('aria-hidden', open ? 'false' : 'true');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      toggle.setAttribute('aria-label', open ? 'Fermer le menu' : 'Ouvrir le menu');
      document.body.classList.toggle('no-scroll', open);
      if (open) {
        const firstLink = drawer.querySelector('a, button');
        if (firstLink) firstLink.focus({ preventScroll: true });
      }
    }

    toggle.addEventListener('click', () => setOpen(!drawer.classList.contains('is-open')));
    drawer.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => setOpen(false));
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && drawer.classList.contains('is-open')) {
        setOpen(false);
        toggle.focus();
      }
    });
    document.addEventListener('click', (event) => {
      if (!drawer.classList.contains('is-open')) return;
      if (drawer.contains(event.target) || toggle.contains(event.target)) return;
      setOpen(false);
    });
  }

  /* ----- Countdowns -------------------------------------------------------- */
  function initCountdowns() {
    const nodes = Array.from(document.querySelectorAll('[data-countdown]'));
    if (!nodes.length) return;

    const timers = nodes.map((node) => {
      const targetRaw = node.getAttribute('data-target');
      const target = targetRaw ? new Date(targetRaw) : null;
      if (!target || Number.isNaN(target.getTime())) return null;

      const units = {};
      node.querySelectorAll('[data-unit]').forEach((el) => {
        units[el.getAttribute('data-unit')] = el;
      });

      const pad = (value) => String(Math.max(0, value)).padStart(2, '0');

      function render() {
        const diff = target.getTime() - Date.now();
        if (diff <= 0) {
          Object.keys(units).forEach((key) => {
            units[key].textContent = '00';
          });
          node.classList.add('is-finished');
          node.dispatchEvent(new CustomEvent('countdown:finished', { bubbles: true }));
          return false;
        }
        const totalSeconds = Math.floor(diff / 1000);
        const days = Math.floor(totalSeconds / 86400);
        const hours = Math.floor((totalSeconds % 86400) / 3600);
        const minutes = Math.floor((totalSeconds % 3600) / 60);
        const seconds = totalSeconds % 60;
        if (units.days) units.days.textContent = pad(days);
        if (units.hours) units.hours.textContent = pad(hours);
        if (units.minutes) units.minutes.textContent = pad(minutes);
        if (units.seconds) units.seconds.textContent = pad(seconds);
        return true;
      }

      if (render()) {
        const timer = window.setInterval(() => {
          if (!render()) window.clearInterval(timer);
        }, 1000);
        return timer;
      }
      return null;
    });
    // Individual timers are self-clearing; nothing else to keep.
    void timers;
  }

  /* ----- Scroll reveal ----------------------------------------------------- */
  function initReveal() {
    const items = Array.from(document.querySelectorAll('[data-reveal]'));
    if (!items.length) return;
    if (prefersReducedMotion || !('IntersectionObserver' in window)) {
      items.forEach((item) => item.classList.add('is-visible'));
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: '0px 0px -28px 0px' }
    );
    items.forEach((item) => observer.observe(item));
  }

  /* ----- Category filters -------------------------------------------------- */
  function initFilters() {
    const bar = document.querySelector('[data-filter-bar]');
    const container = document.querySelector('[data-filter-items]');
    if (!bar || !container) return;
    const buttons = Array.from(bar.querySelectorAll('[data-filter]'));
    const items = Array.from(container.querySelectorAll('[data-group]'));
    const empty = document.querySelector('[data-filter-empty]');

    function apply(value) {
      buttons.forEach((btn) => {
        const active = btn.getAttribute('data-filter') === value;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      let visible = 0;
      items.forEach((item) => {
        const match = value === 'all' || item.getAttribute('data-group') === value;
        item.hidden = !match;
        if (match) {
          visible += 1;
          if (item.hasAttribute('data-reveal')) item.classList.add('is-visible');
        }
      });
      if (empty) empty.hidden = visible !== 0;
    }

    buttons.forEach((btn) => {
      btn.addEventListener('click', () => apply(btn.getAttribute('data-filter') || 'all'));
    });
  }

  /* ----- Confirmation forms ------------------------------------------------ */
  function initConfirmForms() {
    document.querySelectorAll('form[data-confirm]').forEach((form) => {
      let confirmed = false;
      form.addEventListener('submit', (event) => {
        if (confirmed) return;
        const message = form.getAttribute('data-confirm') || 'Confirmer cette action ?';
        if (!window.confirm(message)) {
          event.preventDefault();
          return;
        }
        confirmed = true;
      });
    });
  }

  /* ----- Copy buttons ------------------------------------------------------ */
  function copyToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).catch(() => fallbackCopy(text));
    }
    return Promise.resolve(fallbackCopy(text));
  }

  function fallbackCopy(text) {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.top = '-1000px';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try {
      ok = document.execCommand('copy');
    } catch (err) {
      ok = false;
    }
    area.remove();
    return ok;
  }

  function initCopyButtons() {
    document.querySelectorAll('[data-copy]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const value = btn.getAttribute('data-copy') || '';
        if (!value) return;
        try {
          await copyToClipboard(value);
          if (window.showToast) window.showToast('Lien copié dans le presse-papiers.', 'success');
        } catch (err) {
          if (window.showToast) window.showToast("Impossible de copier automatiquement. Sélectionne le lien à la main.", 'error');
        }
      });
    });
  }

  /* ----- Password visibility ----------------------------------------------- */
  function initPasswordToggles() {
    document.querySelectorAll('[data-toggle-password]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const wrap = btn.closest('.password-field') || btn.parentElement;
        if (!wrap) return;
        const input = wrap.querySelector('input');
        if (!input) return;
        const show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        btn.setAttribute('aria-pressed', show ? 'true' : 'false');
        btn.setAttribute('aria-label', show ? 'Masquer le mot de passe' : 'Afficher le mot de passe');
        if (show) input.focus({ preventScroll: true });
      });
    });
  }

  /* ----- Confetti ---------------------------------------------------------- */
  let confettiRunning = false;

  function launchConfetti(duration) {
    const canvas = document.querySelector('[data-confetti]');
    if (!canvas || prefersReducedMotion || confettiRunning) return;
    const ctx = canvas.getContext && canvas.getContext('2d');
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    let width = window.innerWidth;
    let height = window.innerHeight;

    function sizeCanvas() {
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      canvas.style.width = width + 'px';
      canvas.style.height = height + 'px';
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    sizeCanvas();

    const colors = ['#5d1519', '#e8471d', '#d7a84b', '#f6efe2', '#ffffff', '#2f7d55'];
    const pieces = [];
    const count = width < 640 ? 90 : 150;

    function spawn(side) {
      const fromLeft = side === 0;
      pieces.push({
        x: fromLeft ? -10 : width + 10,
        y: height * (0.72 + Math.random() * 0.12),
        vx: (fromLeft ? 1 : -1) * (280 + Math.random() * 620),
        vy: -(620 + Math.random() * 520),
        w: 7 + Math.random() * 7,
        h: 10 + Math.random() * 8,
        color: colors[Math.floor(Math.random() * colors.length)],
        angle: Math.random() * Math.PI * 2,
        spin: (Math.random() - 0.5) * 12,
        flip: Math.random() * Math.PI,
        flipSpeed: 4 + Math.random() * 7,
        gravity: 900 + Math.random() * 260,
      });
    }
    for (let i = 0; i < count; i += 1) spawn(i % 2);

    confettiRunning = true;
    const total = duration || 2400;
    const start = performance.now();
    let last = start;

    function frame(now) {
      const elapsed = now - start;
      const dt = Math.min((now - last) / 1000, 0.034);
      last = now;
      ctx.clearRect(0, 0, width, height);

      const fadeStart = total - 650;
      ctx.globalAlpha = elapsed > fadeStart ? Math.max(0, 1 - (elapsed - fadeStart) / 650) : 1;

      pieces.forEach((p) => {
        p.vy += p.gravity * dt;
        p.vx *= 1 - 0.45 * dt;
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.angle += p.spin * dt;
        p.flip += p.flipSpeed * dt;

        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.angle);
        const squash = Math.cos(p.flip);
        ctx.scale(1, Math.max(0.15, Math.abs(squash)));
        ctx.fillStyle = p.color;
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
        ctx.restore();
      });

      if (elapsed < total) {
        window.requestAnimationFrame(frame);
      } else {
        ctx.clearRect(0, 0, width, height);
        ctx.globalAlpha = 1;
        confettiRunning = false;
      }
    }
    window.requestAnimationFrame(frame);

    window.addEventListener(
      'resize',
      () => {
        if (confettiRunning) sizeCanvas();
      },
      { passive: true }
    );
  }
  window.launchConfetti = launchConfetti;

  function initConfettiOnLoad() {
    const trigger = document.querySelector('[data-confetti-trigger]');
    const flag = document.body && document.body.dataset.confettiOnLoad === '1';
    if (!trigger && !flag) return;
    if (prefersReducedMotion) return;
    window.setTimeout(() => launchConfetti(2600), 450);
  }

  /* ----- Ranking vote (AJAX) ----------------------------------------------- */
  function initVoteForms() {
    document.querySelectorAll('[data-vote-form]').forEach((form) => {
      const authenticated = form.getAttribute('data-authenticated') === 'true';
      const loginUrl = form.getAttribute('data-login-url') || '';
      const minRank = parseInt(form.getAttribute('data-min-rank') || '0', 10) || 0;
      const cards = Array.from(form.querySelectorAll('.vote-card'));
      const cardById = new Map();
      cards.forEach((card) => cardById.set(Number(card.getAttribute('data-nominee-id')), card));
      const maxRank = parseInt(form.getAttribute('data-max-rank') || String(cards.length), 10) || cards.length;

      let ranking = [];
      try {
        const parsed = JSON.parse(form.getAttribute('data-initial-ranking') || '[]');
        if (Array.isArray(parsed)) {
          ranking = parsed
            .map((item) => Number(item))
            .filter((id, index, list) => cardById.has(id) && list.indexOf(id) === index);
        }
      } catch (err) {
        ranking = [];
      }
      let savedRanking = ranking.slice();
      let hasStoredRanking = ranking.length > 0;
      let wasAllVoted = form.getAttribute('data-all-voted') === 'true';
      let submitting = false;

      const dock = form.querySelector('[data-vote-dock]');
      const dockLabel = form.querySelector('[data-vote-dock-label]');
      const dockName = form.querySelector('[data-vote-dock-name]');
      const dockHint = form.querySelector('[data-vote-dock-hint]');
      const submitBtn = form.querySelector('[data-vote-submit]');
      const submitLabel = form.querySelector('[data-vote-submit-label]');
      const nextLink = form.querySelector('[data-vote-next]');
      const nextLabel = form.querySelector('[data-vote-next-label]');
      const recap = form.querySelector('[data-rank-recap]');
      const recapList = form.querySelector('[data-rank-list]');
      const recapCount = form.querySelector('[data-rank-count]');

      const hiddenInputs = document.createElement('div');
      hiddenInputs.hidden = true;
      form.appendChild(hiddenInputs);

      function nameOf(id) {
        const card = cardById.get(id);
        return card ? card.getAttribute('data-nominee-name') || '' : '';
      }

      function sameAsSaved() {
        return ranking.length === savedRanking.length && ranking.every((id, index) => id === savedRanking[index]);
      }

      function summaryText(limit) {
        const parts = ranking.slice(0, limit || 5).map((id, index) => (index + 1) + '. ' + nameOf(id));
        if (ranking.length > (limit || 5)) parts.push('+' + (ranking.length - (limit || 5)));
        return parts.join(' · ');
      }

      function syncHiddenInputs() {
        hiddenInputs.textContent = '';
        ranking.forEach((id) => {
          const input = document.createElement('input');
          input.type = 'hidden';
          input.name = 'ranking';
          input.value = String(id);
          hiddenInputs.appendChild(input);
        });
      }

      function syncCards() {
        cards.forEach((card) => {
          const id = Number(card.getAttribute('data-nominee-id'));
          const index = ranking.indexOf(id);
          const rank = index + 1;
          card.classList.toggle('is-ranked', index !== -1);
          const badge = card.querySelector('[data-rank-badge]');
          if (badge) badge.textContent = rank > 0 ? String(rank) : '';
          const addLabel = card.querySelector('[data-rank-add-label]');
          if (addLabel) addLabel.textContent = rank > 0 ? 'Classé · ' + rank : 'Ajouter au classement';
          const up = card.querySelector('[data-rank-up]');
          const down = card.querySelector('[data-rank-down]');
          if (up) up.disabled = index <= 0;
          if (down) down.disabled = index === -1 || index >= ranking.length - 1;
          const select = card.querySelector('[data-rank-select]');
          if (select) {
            select.value = rank > 0 ? String(rank) : '';
            select.disabled = true;
          }
        });
      }

      function syncRecap() {
        if (!recap || !recapList) return;
        const count = ranking.length;
        recap.hidden = count === 0;
        recapList.textContent = '';
        ranking.forEach((id, index) => {
          const item = document.createElement('li');
          item.className = 'rank-recap__item';
          const num = document.createElement('span');
          num.className = 'rank-recap__num';
          num.textContent = String(index + 1);
          const name = document.createElement('span');
          name.className = 'rank-recap__name';
          name.textContent = nameOf(id);
          item.appendChild(num);
          item.appendChild(name);
          recapList.appendChild(item);
        });
        if (recapCount) {
          recapCount.textContent = count < minRank
            ? count + '/' + minRank + ' minimum'
            : count + '/' + maxRank + ' classés';
        }
      }

      function updateDock() {
        const count = ranking.length;
        const complete = count >= minRank;
        syncCards();
        syncHiddenInputs();
        syncRecap();

        if (dock) {
          const savedState = hasStoredRanking && sameAsSaved();
          dock.classList.toggle('is-done', savedState);
        }
        if (dockName) {
          if (count === 0) {
            dockName.textContent = dockName.getAttribute('data-empty') || 'Ajoute des nominés à ton classement';
            dockName.classList.add('is-empty');
          } else {
            dockName.textContent = summaryText(5);
            dockName.classList.remove('is-empty');
          }
        }
        if (dockLabel) {
          dockLabel.textContent = hasStoredRanking ? 'Ton classement actuel' : 'Ton classement';
        }
        if (dockHint) {
          dockHint.classList.remove('is-ready', 'is-alert');
          if (!authenticated) {
            dockHint.textContent = 'Connecte-toi pour enregistrer ton classement';
          } else if (!complete) {
            dockHint.textContent = count + '/' + minRank + ' minimum · jusqu\'à ' + maxRank + ' nominés';
          } else {
            dockHint.textContent = count + ' nominé' + (count > 1 ? 's' : '') + ' classé' + (count > 1 ? 's' : '') + ' sur ' + maxRank +
              (count < maxRank ? ' · tu peux en ajouter' : ' · complet');
            dockHint.classList.add('is-ready');
          }
        }
        if (submitLabel) {
          submitLabel.textContent = hasStoredRanking ? 'Modifier mon classement' : 'Valider mon classement';
        }
      }

      function pulseCard(id) {
        const card = cardById.get(id);
        if (!card) return;
        card.classList.remove('is-moving');
        void card.offsetWidth;
        card.classList.add('is-moving');
        window.setTimeout(() => card.classList.remove('is-moving'), 320);
      }

      function addNominee(id) {
        if (ranking.includes(id) || !cardById.has(id)) return;
        ranking.push(id);
        updateDock();
        pulseCard(id);
      }

      function removeNominee(id) {
        const index = ranking.indexOf(id);
        if (index === -1) return;
        ranking.splice(index, 1);
        updateDock();
      }

      function moveNominee(id, delta) {
        const index = ranking.indexOf(id);
        const target = index + delta;
        if (index === -1 || target < 0 || target >= ranking.length) return;
        [ranking[index], ranking[target]] = [ranking[target], ranking[index]];
        updateDock();
        pulseCard(id);
      }

      cards.forEach((card) => {
        const id = Number(card.getAttribute('data-nominee-id'));
        card.addEventListener('click', (event) => {
          if (event.target.closest('button, select, label, a')) return;
          if (!card.classList.contains('is-ranked')) addNominee(id);
        });
        const addBtn = card.querySelector('[data-rank-add]');
        if (addBtn) {
          addBtn.addEventListener('click', (event) => {
            event.stopPropagation();
            addNominee(id);
          });
        }
        const upBtn = card.querySelector('[data-rank-up]');
        if (upBtn) {
          upBtn.addEventListener('click', (event) => {
            event.stopPropagation();
            moveNominee(id, -1);
          });
        }
        const downBtn = card.querySelector('[data-rank-down]');
        if (downBtn) {
          downBtn.addEventListener('click', (event) => {
            event.stopPropagation();
            moveNominee(id, 1);
          });
        }
        const removeBtn = card.querySelector('[data-rank-remove]');
        if (removeBtn) {
          removeBtn.addEventListener('click', (event) => {
            event.stopPropagation();
            removeNominee(id);
          });
        }
      });

      updateDock();

      form.addEventListener('submit', async (event) => {
        if (!authenticated) {
          event.preventDefault();
          if (loginUrl) window.location.assign(loginUrl);
          return;
        }
        event.preventDefault();
        if (submitting) return;

        if (ranking.length < minRank) {
          const message = minRank >= maxRank
            ? 'Classe tous les ' + minRank + ' nominés de cette catégorie avant de valider.'
            : 'Classe au moins ' + minRank + ' nominés avant de valider ton classement.';
          if (window.showToast) window.showToast(message, 'warning');
          if (dockHint) {
            dockHint.classList.add('is-alert');
            window.setTimeout(() => dockHint.classList.remove('is-alert'), 1600);
          }
          const firstUnranked = cards.find((card) => !card.classList.contains('is-ranked'));
          if (firstUnranked) firstUnranked.scrollIntoView({ behavior: prefersReducedMotion ? 'auto' : 'smooth', block: 'center' });
          return;
        }

        const csrfInput = form.querySelector('input[name="csrfmiddlewaretoken"]');
        const payload = new FormData();
        ranking.forEach((id) => payload.append('ranking', String(id)));
        if (csrfInput) payload.append('csrfmiddlewaretoken', csrfInput.value);

        submitting = true;
        if (submitBtn) {
          submitBtn.classList.add('is-loading');
          submitBtn.disabled = true;
        }
        const grid = form.querySelector('.vote-grid');
        if (grid) grid.style.pointerEvents = 'none';

        try {
          const response = await fetch(form.action, {
            method: 'POST',
            body: payload,
            credentials: 'same-origin',
            headers: {
              'X-Requested-With': 'XMLHttpRequest',
              Accept: 'application/json',
              ...(csrfInput ? { 'X-CSRFToken': csrfInput.value } : {}),
            },
          });
          let data = null;
          try {
            data = await response.json();
          } catch (err) {
            data = null;
          }

          if (response.ok && data && data.ok) {
            hasStoredRanking = true;
            if (Array.isArray(data.ranking)) {
              ranking = data.ranking.map((item) => Number(item.id)).filter((id) => cardById.has(id));
            }
            savedRanking = ranking.slice();
            updateDock();

            const payloadRanking = Array.isArray(data.ranking) ? data.ranking : [];
            const summary = payloadRanking.slice(0, 5).map((item) => item.position + '. ' + item.name).join(' · ') +
              (payloadRanking.length > 5 ? ' · +' + (payloadRanking.length - 5) : '');

            const notice = document.querySelector('[data-vote-notice]');
            if (notice) {
              notice.classList.remove('notice--wine');
              notice.classList.add('notice--success');
              const noticeText = notice.querySelector('[data-vote-notice-text]');
              if (noticeText) noticeText.textContent = 'Ton classement : ' + summary;
              const noticeIcon = notice.querySelector('.icon');
              if (noticeIcon) {
                noticeIcon.outerHTML =
                  '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.5 2.5 4.5-5"/></svg>';
              }
            }

            if (nextLink) {
              if (data.next_url) nextLink.setAttribute('href', data.next_url);
              if (data.next_label) {
                if (nextLabel) nextLabel.textContent = data.next_label;
                else nextLink.textContent = data.next_label;
              }
            }

            const progress = document.querySelector('[data-vote-progress]');
            if (progress && data.progress_percent !== undefined && data.progress_percent !== null) {
              progress.style.width = Math.max(0, Math.min(100, Number(data.progress_percent))) + '%';
            }
            const progressCount = document.querySelector('[data-vote-count]');
            if (progressCount && data.voted_count !== undefined) {
              progressCount.textContent = data.voted_count + '/' + (data.total_categories || 0) + ' classées';
            }

            const activeChip = document.querySelector('.cat-chip-nav__item.is-active');
            if (activeChip) activeChip.classList.add('is-done');

            if (window.showToast) {
              window.showToast(data.message || 'Ton classement a bien été enregistré.', 'success');
            }

            if (data.all_voted && !wasAllVoted && window.launchConfetti) {
              window.setTimeout(() => window.launchConfetti(1900), 160);
            }
            wasAllVoted = Boolean(data.all_voted);
          } else {
            const code = data && data.code;
            const message = (data && data.message) || "Ton classement n'a pas pu être enregistré. Réessaie.";
            if (code === 'auth' && data && data.login_url) {
              window.location.assign(data.login_url);
              return;
            }
            if (window.showToast) window.showToast(message, 'error');
            if (code === 'not_open' || code === 'closed' || code === 'category_unavailable') {
              window.setTimeout(() => window.location.reload(), 1200);
            }
          }
        } catch (err) {
          if (window.showToast) {
            window.showToast('Connexion interrompue. Vérifie ton réseau puis réessaie.', 'error');
          }
        } finally {
          submitting = false;
          if (submitBtn) {
            submitBtn.classList.remove('is-loading');
            submitBtn.disabled = false;
          }
          if (grid) grid.style.pointerEvents = '';
        }
      });
    });
  }

  /* ----- Boot -------------------------------------------------------------- */
  function init() {
    initToasts();
    initMobileDrawer();
    initCountdowns();
    initReveal();
    initFilters();
    initConfirmForms();
    initCopyButtons();
    initPasswordToggles();
    initVoteForms();
    initConfettiOnLoad();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
