// Mount after React has hydrated the static hero. Its still image is the fallback.
export function mountHeroSmoke(preview) {
  const hero = preview.closest('.print-hero');
  const enabled = matchMedia('(min-width: 850px) and (prefers-reduced-motion: no-preference)');
  const smoke = document.createElement('video');
  smoke.className = 'print-hero__smoke';
  smoke.setAttribute('aria-hidden', 'true');
  smoke.muted = true;
  smoke.loop = true;
  smoke.playsInline = true;
  smoke.disablePictureInPicture = true;

  function syncSmoke() {
    if (!enabled.matches || preview.paused || document.hidden) {
      smoke.pause();
      if (!enabled.matches) smoke.remove();
      return;
    }

    if (!smoke.src) smoke.src = '/yp-demo/img/home-hero/studio-smoke.mp4';
    if (!smoke.isConnected) hero.append(smoke);
    smoke.play().catch(() => smoke.classList.remove('is-playing'));
  }

  // The existing play/pause button controls both layers.
  smoke.addEventListener('playing', () => smoke.classList.add('is-playing'));
  smoke.addEventListener('error', () => smoke.classList.remove('is-playing'));
  preview.addEventListener('playing', syncSmoke);
  preview.addEventListener('pause', syncSmoke);
  enabled.addEventListener('change', syncSmoke);
  document.addEventListener('visibilitychange', syncSmoke);
  syncSmoke();

  return () => {
    enabled.removeEventListener('change', syncSmoke);
    document.removeEventListener('visibilitychange', syncSmoke);
    preview.removeEventListener('playing', syncSmoke);
    preview.removeEventListener('pause', syncSmoke);
    smoke.pause();
    smoke.remove();
  };
}
