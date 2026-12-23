/* ==========================================================================
   Anime Awards 2026 — Coulisses (dashboard) interactions
   ========================================================================== */
(function () {
  'use strict';

  /* ----- Sidebar drawer (mobile / tablet) ---------------------------------- */
  function initSidebar() {
    const menuBtn = document.querySelector('[data-dash-menu]');
    const sidebar = document.querySelector('[data-dash-sidebar]');
    const overlay = document.querySelector('[data-dash-overlay]');
    if (!menuBtn || !sidebar) return;

    function setOpen(open) {
      sidebar.classList.toggle('is-open', open);
      if (overlay) overlay.classList.toggle('is-visible', open);
      document.body.classList.toggle('no-scroll', open);
      menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
      menuBtn.setAttribute('aria-label', open ? 'Fermer le menu' : 'Ouvrir le menu');
    }

    menuBtn.addEventListener('click', () => setOpen(!sidebar.classList.contains('is-open')));
    if (overlay) overlay.addEventListener('click', () => setOpen(false));
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && sidebar.classList.contains('is-open')) {
        setOpen(false);
        menuBtn.focus();
      }
    });
    sidebar.querySelectorAll('.dash-nav__item').forEach((link) => {
      link.addEventListener('click', () => {
        if (window.matchMedia('(max-width: 1023px)').matches) setOpen(false);
      });
    });
    window.addEventListener('resize', () => {
      if (window.matchMedia('(min-width: 1024px)').matches && sidebar.classList.contains('is-open')) {
        setOpen(false);
      }
    });
  }

  /* ----- Demo credentials: fill organizer login ---------------------------- */
  function initFillLogin() {
    const buttons = document.querySelectorAll('[data-fill-login]');
    if (!buttons.length) return;

    buttons.forEach((btn) => {
      btn.addEventListener('click', () => {
        const email = btn.getAttribute('data-email') || '';
        const password = btn.getAttribute('data-password') || '';
        const form = document.querySelector('form');
        if (!form) return;
        const emailInput = form.querySelector('input[type="email"], input[name="username"]');
        const passwordInput = form.querySelector('input[type="password"], input[name="password"]');
        if (emailInput) {
          emailInput.value = email;
          emailInput.dispatchEvent(new Event('input', { bubbles: true }));
          emailInput.dispatchEvent(new Event('change', { bubbles: true }));
        }
        if (passwordInput) {
          passwordInput.value = password;
          passwordInput.dispatchEvent(new Event('input', { bubbles: true }));
          passwordInput.dispatchEvent(new Event('change', { bubbles: true }));
        }
        if (window.showToast) {
          window.showToast('Identifiants remplis. Clique sur « Se connecter aux coulisses ».', 'info', { duration: 3500 });
        }
        const submit = form.querySelector('button[type="submit"]');
        if (submit) submit.focus({ preventScroll: true });
      });
    });
  }

  /* ----- Anime select: poster + title preview ------------------------------- */
  function initAnimeSelects() {
    document.querySelectorAll('select[data-action="anime-select"]').forEach((select) => {
      const form = select.closest('form') || document;
      const previewWrap = form.querySelector('[data-anime-preview-wrap]');
      const previewImg = form.querySelector('[data-anime-preview]');
      const previewLabel = form.querySelector('[data-anime-preview-label]');
      const nameInput = form.querySelector('[data-nominee-name]');

      function sync(fillName) {
        const option = select.options[select.selectedIndex];
        const hasValue = option && option.value;
        const title = (option && option.getAttribute('data-title')) || '';
        const studio = (option && option.getAttribute('data-studio')) || '';
        const cover = (option && option.getAttribute('data-cover')) || '';

        if (!hasValue || !title) {
          if (previewWrap) previewWrap.hidden = true;
          return;
        }
        if (previewWrap) previewWrap.hidden = false;
        if (previewImg) {
          if (cover) {
            previewImg.src = cover;
            previewImg.hidden = false;
          } else {
            previewImg.hidden = true;
          }
        }
        if (previewLabel) {
          previewLabel.textContent =
            title +
            (studio ? ' · ' + studio : '') +
            " — l'affiche de cet anime peut servir d'image si aucune image n'est envoyée.";
        }
        if (fillName && nameInput && !nameInput.value.trim()) {
          nameInput.value = title;
        }
      }

      select.addEventListener('change', () => sync(true));
      sync(false);
    });
  }

  /* ----- Image file previews ---------------------------------------------- */
  function initFilePreviews() {
    document.querySelectorAll('form[data-file-form]').forEach((form) => {
      const input = form.querySelector('input[type="file"]');
      if (!input) return;
      let objectUrl = null;

      input.addEventListener('change', () => {
        const file = input.files && input.files[0];
        if (!file || !file.type || !file.type.startsWith('image/')) return;
        if (objectUrl) URL.revokeObjectURL(objectUrl);
        objectUrl = URL.createObjectURL(file);

        document.querySelectorAll('img[data-file-preview]').forEach((img) => {
          img.src = objectUrl;
          img.hidden = false;
          const preview = img.closest('.upload-preview');
          if (preview) preview.hidden = false;
        });
        document.querySelectorAll('[data-file-preview-wrap]').forEach((wrap) => {
          wrap.hidden = false;
        });
      });

      // Some forms also have a dedicated wrapper around the preview image.
      input.addEventListener('change', () => {
        const file = input.files && input.files[0];
        if (!file) return;
        const wrap = form.querySelector('[data-file-preview-wrap]');
        if (wrap) wrap.hidden = !objectUrl;
      });
    });
  }

  /* ----- Boot -------------------------------------------------------------- */
  function init() {
    initSidebar();
    initFillLogin();
    initAnimeSelects();
    initFilePreviews();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
