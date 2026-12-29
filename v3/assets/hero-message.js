// Shows the line of text over the last chapter of the hero video. The words are in the page itself; only the timing is here.
const FROM = 49.4, TO = 55.6; // seconds: just after the deck box closes, until just before the playmat returns

export function mountHeroMessage(video) {
  const message = video.closest('.print-preview').querySelector('.print-preview__message');
  const update = () => message.toggleAttribute('data-shown', video.currentTime >= FROM && video.currentTime < TO);

  // Fires about four times a second, and after a seek or a loop. requestVideoFrameCallback is no good here:
  // its mediaTime keeps counting up in Firefox when the video loops, and Chrome sometimes slows it down.
  video.addEventListener('timeupdate', update);
  return () => video.removeEventListener('timeupdate', update);
}
