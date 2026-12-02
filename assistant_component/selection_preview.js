// The pointer event supplies CSS viewport coordinates. Streamlit scrolls its own
// main element, and the mobile study window normally takes its position from Ask AI.
async function captureSelectionPreview(area) {
  const view = {width: window.innerWidth, height: window.innerHeight, x: window.scrollX, y: window.scrollY};
  const left = Math.max(0, Math.floor(area.left)), top = Math.max(0, Math.floor(area.top));
  const width = Math.min(view.width, Math.ceil(area.right)) - left;
  const height = Math.min(view.height, Math.ceil(area.bottom)) - top;
  if (!(width >= 1 && height >= 1)) throw new Error("The selection is outside the visible page.");

  const tools = document.querySelector(".study-apps");
  const toolRect = tools?.getBoundingClientRect();
  const dialogRect = tools?.querySelector(".study-detail-host:not([hidden])")?.getBoundingClientRect();
  const scroll = ["[data-testid=stMain]", ".study-window-body"].map(selector => {
    const el = document.querySelector(selector);
    return {selector, x: el?.scrollLeft || 0, y: el?.scrollTop || 0};
  });
  const excluded = ".pda, .pda-overlay, [data-testid=stDialog], [role=tabpanel][hidden], iframe, input[type=password], " +
    "input[autocomplete=current-password], input[autocomplete=new-password], input[autocomplete=one-time-code]";
  const renderer = globalThis.html2canvas;
  if (typeof renderer !== "function") throw new Error("The local image renderer is unavailable.");
  const canvas = await renderer(document.documentElement, {
    x: view.x + left, y: view.y + top, width, height,
    windowWidth: view.width, windowHeight: view.height, scrollX: view.x, scrollY: view.y,
    scale: Math.min(window.devicePixelRatio || 1, 2, 1600 / Math.max(width, height)),
    backgroundColor: "#f3f4ec", logging: false, allowTaint: false, removeContainer: true,
    ignoreElements: el => el.matches(excluded),
    onclone: doc => {
      const dock = doc.querySelector(".study-apps");
      if (dock && toolRect?.width) {
        // The assistant is deliberately absent from the clone. Preserve the exact
        // geometry it left behind, including the two-window layout on a phone.
        doc.body.append(dock);
        Object.assign(dock.style, {left: toolRect.left + "px", top: toolRect.top + "px",
          right: "auto", bottom: "auto", width: toolRect.width + "px", height: toolRect.height + "px"});
        const dialog = dock.querySelector(".study-detail-host");
        if (dialog && dialogRect?.width) {
          Object.assign(dialog.style, {left: (dialogRect.left - toolRect.left) + "px",
            top: (dialogRect.top - toolRect.top) + "px", bottom: "auto", right: "auto",
            width: dialogRect.width + "px", height: dialogRect.height + "px", maxWidth: "none",
            maxHeight: "none", transform: "none"});
          // The window sits above different page layers; give its scrolling body
          // the same opaque paper that is behind it in the composited browser view.
          dialog.querySelector(".study-window-body").style.backgroundColor =
            doc.defaultView.getComputedStyle(dialog).backgroundColor;
          // Browser-native select indicators have no DOM for the renderer to paint.
          const arrow = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6" viewBox="0 0 10 6">' +
            '<path d="m1 1 4 4 4-4" fill="none" stroke="#19372e" stroke-width="1.7"/></svg>';
          for (const select of dialog.querySelectorAll("select")) {
            select.style.backgroundImage = `url("data:image/svg+xml,${encodeURIComponent(arrow)}")`;
            select.style.backgroundPosition = (select.clientWidth - 13) + "px " + (select.clientHeight / 2 - 3) + "px";
            select.style.backgroundRepeat = "no-repeat";
          }
        }
      }
      for (const item of scroll) doc.querySelector(item.selector)?.scrollTo(item.x, item.y);
    },
  });
  return canvas.toDataURL("image/png");
}
