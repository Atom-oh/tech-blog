(() => {
  const lesson = document.querySelector('#practice');
  const summary = document.querySelector('.short-lesson');
  let frame = lesson.querySelector('iframe');
  // Only a player that was used can be playing. Commanding one that is still starting throws inside YouTube.
  let used = false;
  window.addEventListener('blur', () => { if (document.activeElement === frame) used = true; });

  // Chapter links point at YouTube; with JavaScript they seek the embedded player instead.
  lesson.querySelectorAll('[data-second]').forEach(link => {
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const url = new URL(frame.src);
      url.searchParams.set('start', link.dataset.second);
      url.searchParams.set('autoplay', '1');
      // A replaced element, unlike a new src, adds no history entry.
      const next = frame.cloneNode();
      next.loading = 'eager';
      next.src = url;
      frame.replaceWith(next);
      frame = next;
      used = true;
      if (summary) summary.open = false;
      frame.scrollIntoView({block: 'center'});
    });
  });

  function revealSummary() {
    if (location.hash !== '#explainer') return;
    if (summary) summary.open = true;
    else lesson.scrollIntoView();
  }
  revealSummary();
  window.addEventListener('hashchange', revealSummary);
  if (!summary) return;
  summary.addEventListener('toggle', () => {
    if (summary.open) {
      if (used) frame.contentWindow.postMessage(JSON.stringify({event: 'command', func: 'pauseVideo', args: []}), '*');  // no secrets, and the frame may still be blank
    } else {
      const short = summary.querySelector('iframe');
      // Replacing the element stops playback; reassigning src of a hidden lazy iframe does not.
      if (short) short.replaceWith(short.cloneNode());
    }
  });
})();
