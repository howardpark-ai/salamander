"use strict";
/* The attachment part of a chat composer, on its own: the attach button (and the Android two-entry menu), the chips of what is
   attached, the upload of each file, the shrink of a big image, drag and drop, and the paste de-duplication. It uses nothing of
   the page it is in (no app.js global): the page hands over a config object and gets a handle back. Styled by attach.css.

     const att = SalaAttach.create(hostEl, {
       endpoint,        // the upload address; an image is POSTed to it whole, any other file to <endpoint>?name=<its name> (default "api/upload")
       fetch,           // the page's own (authenticated) fetch, used for an image's upload (default window.fetch)
       limits,          // {perFile, perImageSource, maxFiles, totalBytes, reencodeOver}: bytes; maxFiles and totalBytes are unlimited by default
       onChange,        // (uploads) after the chips were drawn: the page's send button reads uploads here
       onChosen,        // (file) for each file the owner chose, pasted or dropped, before it is attached
       onStatus,        // (message | () => message, kind) a notice such as an upload that failed; kind "error". Default: a line under the chips
       onUnauthorized,  // () a file upload came back 401: the page checks its sign-in
       keep,            // {load(owner) -> rows, save(owner, rows, removing) -> bool}: the chips are kept per owner (the page's session);
                        // show(owner) switches, sync(owner) takes what another tab wrote. A row is one chip, by its `key`.
                        // old(row | chip) -> bool, optional: too old to bring back; a chip already here stays
       pickOwner,       // () -> owner | null: whose a chooser's pick is; null holds the file until the first show(owner) (with `keep`)
       onChoosing,      // (open, files) a file chooser (or the camera) was opened, or is over with that many files chosen
       t,               // (key, vars) -> text; the keys are DEFAULT_WORDS' (English). A key the page does not know falls back to English
       isBusy,          // () -> true while the page is sending: the attach button is disabled and does nothing
       dropTarget,      // the element drag and drop is watched on (the page's window); none: no drop handling. A drop goes to the nearest composer only
       takesDrops,      // () -> false while the composer is off screen: nothing is attached, and the browser still does not open the file (default: always true)
       chipsEl,         // the element the chips are drawn in (default: a new one put before hostEl)
       renderSend,      // (slotEl) the page puts its own send button in the slot, which is the last child of hostEl
     });
     handle: getUploads(), clear(), add(files), isUploading(), bindPaste(editableEl), and for a page with its own editor:
             handlePaste(e), handleBeforeInput(e), pasteFromClipboard(), seenInEarlierLink(link, file, at), addImage(file), restore(entries),
             render(), refresh(), limits

   hostEl gets, at its start, the attach button, its menu and the two hidden file inputs, in this order. Their ids (and the
   default chips element's) go to the first composer of a document only: a later one has none, so no id is ever twice there. */
(function () {
  if (window.SalaAttach) return;

  const MB = 1024 * 1024;
  const DEFAULT_WORDS = {
    "app.up.attached": "attached image",
    "app.up.failed": "Upload failed: {name}: {msg}",
    "app.up.failedMeta": "Failed: {error}",
    "app.up.file": "Attached file {name}",
    "app.up.imgEmpty": "That image came through empty. Try attaching it again.",
    "app.up.imgFailed": "Image upload failed: {msg}",
    "app.up.notKept": "These attachments will not survive a reload: this browser could not store them.",
    "app.up.interrupted": "upload was interrupted, attach it again",
    "app.up.retry": "Try {name} again",
    "app.up.imgTooBig": "This image is {size}, over the {limit} limit, and could not be made small enough to attach.",
    "app.up.lost": "the connection was lost",
    "app.up.noFile": "no file",
    "app.up.notAttached": "Not attached: {what} (png, jpeg, gif or webp only).",
    "app.up.progress": "Uploading {pct}% of {size}",
    "app.up.readFailed": "Could not read the inserted image: {msg}",
    "app.up.remove": "Remove {name}",
    "app.up.removeImage": "Remove image",
    "app.up.tooLarge": "too large ({size}; the limit is {max})",
    "app.up.unknownType": "unknown type",
    "app.up.server.disk": "the server is out of disk space",
    "app.up.server.badName": "the server could not use this file name",
    "app.up.server.diskFloor": "the server does not have enough disk space (it must leave {limit} free)",
    "app.up.server.diskStopped": "the server's disk is nearly full; stopped at {size}",
    "app.up.server.empty": "the file arrived empty",
    "app.up.server.fileLimit": "the file is over the server's limit of {limit}",
    "app.up.server.imageLimit": "the image is over the server's limit of {limit}",
    "app.up.server.imageType": "the server does not take this image type ({type})",
    "app.up.server.noUpload": "the server no longer has this upload",
    "app.up.server.outOfStep": "the upload got out of step with the server",
    "app.up.server.overDeclared": "more arrived than the file's stated size",
    "app.up.server.pieceLimit": "one piece of the file is over the server's limit of {limit}",
    "app.up.server.size": "the file is over the server's size limit",
    "app.up.server.type": "the server does not take this type",
    "app.why.http": "the server answered {status}",
    "ui.cmp.attach": "Attach files",
    "ui.cmp.menu": "Attach menu",
    "ui.cmp.photos": "Photos and videos",
    "ui.cmp.files": "Files and camera",
    "ui.cmp.paste": "Paste image",
    "attach.pasteNone": "No image on the clipboard.",
    "attach.pasteRefused": "The clipboard could not be read ({msg}).",
    "attach.pasteUnsupported": "This browser cannot read the clipboard from a page.",
    "attach.tooMany": "Not attached: at most {max} files.",
    "attach.totalTooBig": "Not attached: the files together would be over {max}.",
  };
  const fill = (s, vars) => String(s).replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] != null ? vars[k] : m));

  const h = (tag, attrs = {}, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids) if (c != null) n.append(c);
    return n;
  };

  const ATTACH_ICON = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 8l-7 7a2 2 0 0 0 3 3l7.5-7.5a4 4 0 0 0-6-6L6 12a6 6 0 0 0 8.5 8.5l6-6"/></svg>';

  // ---- pure helpers (no page state) ----
  function humanSize(n) {
    if (!(n >= 0)) return "";
    if (n < 1024) return n + " B";
    const units = ["KB", "MB", "GB"];
    let v = n / 1024, i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return (v >= 10 ? Math.round(v) : v.toFixed(1)) + " " + units[i];
  }
  function fileIcon() {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 20 20"); svg.setAttribute("width", "20"); svg.setAttribute("height", "20");
    svg.setAttribute("class", "fc-icon"); svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", "M5 2.5h6.5L15 6v11.5H5zM11.5 2.5V6H15");
    path.setAttribute("fill", "none"); path.setAttribute("stroke", "currentColor");
    path.setAttribute("stroke-width", "1.4"); path.setAttribute("stroke-linejoin", "round");
    svg.append(path);
    return svg;
  }

  // A file sent to a session is read back from GET api/upload/<folder>/<name> (routes_upload.py). A video is a player card: the browser's own first
  // frame is its poster (preload="metadata", and #t=0.1 so a phone that shows no frame before play shows one), the card as wide as its bubble and no wider.
  // Any other file is a chip that downloads it. `ref` is the stored "<folder>/<name>".
  const VIDEO_EXT = /\.(mp4|m4v|webm|mov)$/i;
  const isVideoName = (name) => VIDEO_EXT.test(name || "");
  const uploadUrl = (ref) => {
    const url = "api/upload/" + String(ref).split("/").map(encodeURIComponent).join("/");
    return window.SalaHost ? window.SalaHost.here(url) : url;   // the machine whose chat is on screen
  };
  function videoCard(ref, name) {
    const v = document.createElement("video");
    v.className = "sv-video"; v.controls = true; v.playsInline = true; v.preload = "metadata";
    v.setAttribute("playsinline", ""); v.setAttribute("aria-label", name);
    v.src = uploadUrl(ref) + "#t=0.1";
    const card = document.createElement("div");
    card.className = "sent-video";
    const cap = document.createElement("div");
    cap.className = "sv-name"; cap.textContent = name; cap.title = name;
    card.append(v, cap);
    return card;
  }
  function fileLink(ref, name) {
    const a = document.createElement("a");
    a.className = "sent-file"; a.href = uploadUrl(ref); a.download = name; a.target = "_blank"; a.rel = "noopener"; a.title = name;
    const nm = document.createElement("span");
    nm.className = "sf-name"; nm.textContent = name;
    a.append(fileIcon(), nm);
    return a;
  }
  // the card a sent file draws as: a video's player, any other file's download chip
  const uploadNode = (ref, name) => isVideoName(name) ? videoCard(ref, name) : fileLink(ref, name);

  // An image goes up whole when it is within the limit (limits.perImageSource), its long side is at
  // most IMAGE_MAX_SIDE px, and it is not a big PNG or WebP (below). Otherwise it is redrawn on a canvas at that size and
  // re-encoded before it is sent: Claude scales an image down itself, so the session sees the same picture. PNG is kept only
  // when a pixel is not opaque (JPEG has no alpha, so the see-through parts would turn solid); every other image becomes a
  // JPEG, which is far smaller for a photo or a screenshot. A result still over the limit steps the quality down (JPEG) and
  // then the size, and an image that cannot be made to fit is refused in words (app.up.imgTooBig).
  // A big PNG or WebP is re-encoded as a JPEG even when it fits the limit: the pane's Claude Code takes an image of at most
  // 5 MB as base64 (3.75 MB of bytes) and 2000 px a side, shrinks a bigger one itself and drops the image when that fails; a
  // Ctrl+V of a 3000 x 4000 photo hands over its pixels as a PNG of 19 MB (the photo's own file was 5 MB of JPEG), which
  // the session never received. A photo or a screenshot is a fraction of that as a JPEG; a PNG that holds a see-through pixel
  // stays as it is (the check reads the pixels), and so does a JPEG or a GIF (a GIF would lose its animation).
  // limits.reencodeOver: a PNG or WebP over this many bytes is re-encoded as a JPEG when it has no see-through pixel
  const IMAGE_MAX_SIDE = 4000;               // under the 4096 px side that mobile canvases allow (16.7 MP)
  const JPEG_QUALITIES = [0.92, 0.85, 0.75, 0.6];
  const SHRINK_STEP = 0.75;                  // each further size step keeps this share of the side
  const MIN_SIDE = 320;                      // below this the picture is of no use: give up

  // The picture's pixels, upright (the EXIF turn applied), or null when the browser cannot decode the file.
  async function decodeImage(blob) {
    try {
      if (window.createImageBitmap) return await createImageBitmap(blob, { imageOrientation: "from-image" });
    } catch (e) { /* fall through to an <img>, which also applies the turn */ }
    const url = URL.createObjectURL(blob);
    try {
      const img = new Image();
      img.src = url;
      await img.decode();
      return img;
    } catch (e) {
      return null;
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  const imageSide = (img) => ({ w: img.naturalWidth || img.width, h: img.naturalHeight || img.height });

  // True when any pixel is not fully opaque: read in strips, so a 16 MP canvas is never copied out whole.
  function hasTransparency(ctx, w, h) {
    const strip = Math.max(1, Math.floor(1048576 / w));  // about 1M pixels (4 MB) a read
    for (let y = 0; y < h; y += strip) {
      const d = ctx.getImageData(0, y, w, Math.min(strip, h - y)).data;
      for (let i = 3; i < d.length; i += 4) if (d[i] !== 255) return true;
    }
    return false;
  }
  const canvasBlob = (canvas, type, quality) => new Promise((res) => canvas.toBlob(res, type, quality));

  // The image as it should be sent: the file itself when it needs no shrink, a smaller File when it does, and null when it
  // cannot be made to fit the limit. A file the browser cannot decode goes up as it is when it is within the limit (the
  // server takes it, as before), and counts as one that cannot be made to fit when it is over.
  async function fitImage(file, limits) {
    const asIs = () => (file.size <= limits.perImageSource ? file : null);
    const img = await decodeImage(file);
    if (!img) return asIs();
    const canvas = document.createElement("canvas");
    try {
      const { w: sw, h: sh } = imageSide(img);
      if (!sw || !sh) return asIs();
      const bigLossless = (file.type === "image/png" || file.type === "image/webp") && file.size > limits.reencodeOver;
      if (file.size <= limits.perImageSource && Math.max(sw, sh) <= IMAGE_MAX_SIDE && !bigLossless) return file;
      let scale = Math.min(1, IMAGE_MAX_SIDE / Math.max(sw, sh));
      let png = null;  // decided on the first draw: the pixels do not change between sizes
      for (;;) {
        const w = Math.max(1, Math.round(sw * scale)), h = Math.max(1, Math.round(sh * scale));
        if (Math.max(w, h) < Math.min(MIN_SIDE, Math.max(sw, sh))) return null;
        canvas.width = w; canvas.height = h;
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(img, 0, 0, w, h);
        if (png === null) {
          png = file.type !== "image/jpeg" && hasTransparency(ctx, w, h);
          // a see-through PNG that is only big, not over the limit or too wide, keeps its alpha as it is
          if (png && file.size <= limits.perImageSource && Math.max(sw, sh) <= IMAGE_MAX_SIDE) return file;
        }
        const type = png ? "image/png" : "image/jpeg";
        const made = (blob) => new File([blob], (file.name || "image").replace(/\.[^./\\]+$/, "") + (png ? ".png" : ".jpg"), { type });
        // a big PNG or WebP is steered to limits.reencodeOver by the quality steps, at the same size in pixels; when no step gets
        // there, the smallest result within the limit goes up, never a smaller picture for a size the pane shrinks itself
        const soft = !png && bigLossless ? Math.min(limits.perImageSource, limits.reencodeOver) : limits.perImageSource;
        let best = null;
        for (const q of png ? [undefined] : JPEG_QUALITIES) {
          const blob = await canvasBlob(canvas, type, q);
          if (!blob || blob.type !== type) return asIs();  // a browser without that encoder
          if (blob.size > limits.perImageSource) continue;
          // a re-encode no smaller than a file the server takes anyway is not worth sending
          if (file.size <= limits.perImageSource && blob.size >= file.size) continue;
          if (blob.size <= soft) return made(blob);
          if (!best || blob.size < best.size) best = blob;
        }
        if (best) return made(best);
        if (file.size <= limits.perImageSource) return file;
        scale *= SHRINK_STEP;
      }
    } finally {
      if (img.close) img.close();
      canvas.width = canvas.height = 0;
    }
  }

  // The file's bytes, read once more when the first read comes back empty (a picker or a clipboard sometimes hands over a
  // File whose bytes are not ready yet); an empty second read is the browser's, not the server's.
  async function readImageBytes(file) {
    let buf = await file.arrayBuffer();
    if (!buf.byteLength) {
      await new Promise((r) => setTimeout(r, 150));
      buf = await file.arrayBuffer();
    }
    return buf;
  }

  // A file with no name (an Android keyboard's or a share sheet's blob) is named from its type: pasted-<time>.<ext>, .bin
  // when the type says nothing; the server makes the name safe all the same (safe_upload_name).
  const NAME_EXT = { "video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/ogg": "ogg",
                     "audio/wav": "wav", "application/pdf": "pdf", "application/zip": "zip", "application/json": "json", "text/plain": "txt",
                     "text/markdown": "md", "text/csv": "csv", "text/html": "html", "image/heic": "heic", "image/heif": "heif",
                     "image/avif": "avif", "image/bmp": "bmp", "image/svg+xml": "svg", "image/png": "png", "image/jpeg": "jpg",
                     "image/gif": "gif", "image/webp": "webp" };
  function attachmentName(file) {
    if ((file.name || "").trim()) return file.name;
    const type = (file.type || "").split(";")[0].trim().toLowerCase();
    return `pasted-${Date.now()}.${NAME_EXT[type] || "bin"}`;
  }

  // An image whose type the keyboard did not give: told by its first bytes (the four types the server takes as images)
  async function sniffImageType(blob) {
    const b = new Uint8Array(await blob.slice(0, 12).arrayBuffer());
    const at = (i, str) => [...str].every((c, k) => b[i + k] === c.charCodeAt(0));
    if (b[0] === 0x89 && at(1, "PNG")) return "image/png";
    if (b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return "image/jpeg";
    if (at(0, "GIF8")) return "image/gif";
    if (at(0, "RIFF") && at(8, "WEBP")) return "image/webp";
    return "";
  }
  const IMAGE_EXT = { "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp" };

  // Pasted images are clipboardData.files: it holds one File per item of kind "file", the same objects on every read
  // (HTML spec, [SameObject]); clipboardData.items is read only when files is empty, a net for a browser that fills
  // items alone. Reading both and deduplicating the File objects by their fields attached two chips for one paste
  // (on Android Chrome, and the same on a desktop Chrome): Chromium 155 makes a new File for every
  // items[i].getAsFile() call, "image.png" with lastModified = the time of the call, so the File in files (made when
  // the event was built) and the one getAsFile() returned differed by a few ms, and no field told them apart
  // (web/tests/test_composer_attach.py).
  function clipboardFiles(cd) {
    if (!cd) return [];
    const files = [...(cd.files || [])];
    if (!files.length) for (const i of cd.items || []) if (i.kind === "file") { const f = i.getAsFile(); if (f) files.push(f); }
    return files;
  }
  const clipboardImages = (cd) => clipboardFiles(cd).filter((f) => f.type.startsWith("image/"));
  // What beforeinput takes (it takes every file now; that broke the Android keyboard's image: its clipboard,
  // image suggestions, stickers and GIFs reach the editable through commitContent as an insertion carrying a File of NO
  // TYPE, or no bytes; before, clipboardImages() filtered it out, the browser inserted the <img> itself and liftImage
  // attached it; after, the File went to addFile, the browser's <img> was cancelled, and nothing was attached). A file with no
  // bytes, or with no type and no name that names a kind of file (no extension, or an image's extension), is left to the
  // browser here; a real file of any type, mp4 and PDF included, is taken. The paste event takes every file instead: the
  // editor cancels a paste that holds no text itself, so no <img> would follow, and addAttachment tells an image by its bytes.
  const NAMED_FILE_RE = /\.(?!(?:png|jpe?g|gif|webp|bmp|heic|heif|avif|svg)$)[A-Za-z0-9]{1,10}$/i;
  function leftToBrowser(f) {
    return !f.size || (!f.type && !NAMED_FILE_RE.test(f.name || ""));
  }
  const takenFiles = (cd) => clipboardFiles(cd).filter((f) => !leftToBrowser(f));
  // true when two Files hold the same bytes (read whole; a file that cannot be read counts as different)
  async function sameBytes(a, b) {
    try {
      const [x, y] = await Promise.all([a.arrayBuffer(), b.arrayBuffer()]);
      if (x.byteLength !== y.byteLength) return false;
      const n = x.byteLength >> 2, p = new Uint32Array(x, 0, n), q = new Uint32Array(y, 0, n);
      for (let i = 0; i < n; i++) if (p[i] !== q[i]) return false;
      const u = new Uint8Array(x), v = new Uint8Array(y);
      for (let i = n << 2; i < u.length; i++) if (u[i] !== v[i]) return false;
      return true;
    } catch (e) {
      return false;
    }
  }
  // The files of one event without a picture twice: an image File of the same type and size and the same bytes as an earlier one
  // of the event is left out. Files that are not images are never merged. A single file, or files that differ in type or size,
  // are decided without reading a byte, so a lone paste attaches at once.
  async function distinctPictures(files) {
    const kept = [];
    for (const f of files) {
      let twin = false;
      if (f.type.startsWith("image/")) {
        for (const k of kept) {
          if (k.type === f.type && k.size === f.size && await sameBytes(k, f)) { twin = true; break; }
        }
      }
      if (!twin) kept.push(f);
    }
    return kept;
  }

  const GESTURE_MS = 1000;
  // a chooser gives no sure sign that it closed without a pick: after this long it is taken for closed
  const CHOOSE_MAX_MS = 15 * 60 * 1000;
  // the page back in front with a chooser still unanswered: the pick's `change` follows at once, so after this long there is none
  const BACK_MS = 3000;
  // drops a composer of this document has attached: the nearest drop target hears one first, and it is that composer's alone
  const takenDrops = new WeakSet();

  function create(hostEl, cfg = {}) {
    const limits = { perFile: 500 * MB, perImageSource: 20 * MB, reencodeOver: 5 * MB, maxFiles: Infinity, totalBytes: Infinity, chunkOver: 32 * MB, chunkSize: 8 * MB, ...cfg.limits };
    const endpoint = cfg.endpoint || "api/upload";
    const doFetch = cfg.fetch || ((...a) => window.fetch(...a));
    const isBusy = cfg.isBusy || (() => false);
    const onHost = (u, url) => (window.SalaHost ? window.SalaHost.on(url, u.host) + (u.host ? "&session=" + encodeURIComponent(u.session) : "") : url);
    const tr = (key, vars) => {
      const v = cfg.t ? cfg.t(key, vars) : undefined;
      return typeof v === "string" && v && v !== key ? v : fill(DEFAULT_WORDS[key] || key, vars);
    };

    // the server's refusal of an upload, worded by its status (its own words are English)
    const UPLOAD_WHY = { 413: "app.up.server.size", 415: "app.up.server.type", 507: "app.up.server.disk" };
    const UPLOAD_CODE = {
      imageTooBig: "app.up.server.imageLimit",
      fileTooBig: "app.up.server.fileLimit",
      diskFloor: "app.up.server.diskFloor",
      diskStopped: "app.up.server.diskStopped",
      pieceTooBig: "app.up.server.pieceLimit",
      overDeclared: "app.up.server.overDeclared",
      imageType: "app.up.server.imageType",
      empty: "app.up.server.empty",
      badName: "app.up.server.badName",
      noUpload: "app.up.server.noUpload",
      outOfStep: "app.up.server.outOfStep",
    };
    // the server's limit as it stands: humanSize rounds to the size of a chip, too coarse for a limit
    const exact = (n) => {
      if (!(n >= 0)) return "";
      let v = n, unit = 0;
      while (v >= 1024 && unit < 3) { v /= 1024; unit++; }
      return +v.toPrecision(6) + " " + ["B", "KB", "MB", "GB"][unit];
    };
    // by the server's code; an answer with none (a proxy's) by its status
    const serverWhy = (status, d) => tr(d && Object.hasOwn(UPLOAD_CODE, d.code) ? UPLOAD_CODE[d.code] : UPLOAD_WHY[status] || "app.why.http",
      { status, limit: exact(d?.limit), size: exact(d?.size), type: d?.type });

    let uploads = [];   // the chips on screen, `owner`'s: {id, owner, name, url, uploading, error}
    let uploadSeq = 0;
    let owner = "";             // whose chips are on screen (show)
    const shelf = new Map();    // another owner's chips: their uploads go on
    const early = [];           // files chosen before it was known whose they are
    const newKey = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
    const CHECK_MS = 8000;      // a kept upload the server does not answer for in this long is left to the send

    // ---- whose chips, and keeping them (cfg.keep) ----
    const placeOf = (o) => (o && window.SalaHost
      ? { host: window.SalaHost.hostOf(o), session: window.SalaHost.bare(o) }
      : { host: window.SalaHost?.now || "", session: window.SalaHost?.nowName || "" });
    // a kept chip back. One that was still going up has lost its bytes with its page, and says so; `live`: a tab that is still
    // open has just written it, so it is still going up
    function fromRow(o, r, live) {
      const file = r.kind === "file", going = !!r.uploading && !!live;
      const error = going ? "" : r.uploading || !(r.name || r.error) ? tr("app.up.interrupted") : r.error || "";
      return { id: ++uploadSeq, key: r.key || newKey(), at: r.at || Date.now(), stored: true, live: false, owner: o, ...(file ? { kind: "file" } : {}),
               name: r.name || null, fileName: r.fileName, size: r.size, loaded: 0, host: r.host || "", session: placeOf(o).session,
               uploading: going, error, url: !file && r.name && !error ? readUrl({ name: r.name, host: r.host }) : "" };
    }
    const toRow = (u) => ({ key: u.key, at: u.at, kind: u.kind || "image", name: u.name, fileName: u.fileName, size: u.size, host: u.host || "",
                            error: u.error || "", uploading: !!u.uploading });
    // a chip this tab makes
    const made = (o, props) => ({ id: ++uploadSeq, key: newKey(), at: Date.now(), stored: false, live: true, owner: o, ...props });
    function gone(u) {
      u.removed = true;
      if (u.xhr) u.xhr.abort();
    }
    const old = (x) => !!cfg.keep?.old?.(x);
    // The store is every tab's: it is read fresh, and only the rows of `put` (chips) and `drop` (keys) are changed. A chip that
    // was written before and is no longer there was sent or removed in another tab, and goes here too.
    function write(o, put = [], drop = []) {
      if (!cfg.keep || !o) return true;
      const rows = cfg.keep.load(o).filter((r) => !drop.includes(r.key)), lost = [];
      for (const u of put) {
        const i = rows.findIndex((r) => r.key === u.key);
        if (i >= 0) rows[i] = toRow(u);
        else if (!u.stored || old(u)) rows.push(toRow(u));
        else lost.push(u);
      }
      if (lost.length) { lost.forEach(gone); setList(o, listOf(o).filter((u) => !lost.includes(u))); }
      const ok = cfg.keep.save(o, rows, drop.length > 0) !== false;
      if (ok) for (const u of put) u.stored = !u.removed;
      else {   // what is on screen is not in the store: nothing of it is taken for sent elsewhere
        for (const u of listOf(o)) u.stored = false;
        status(() => tr("app.up.notKept"), "error");
      }
      return ok;
    }
    // what other tabs did to an owner's rows: sent or removed ones go, new ones come, theirs are brought up to date
    function syncList(o) {
      if (!cfg.keep || !o || (o !== owner && !shelf.has(o))) return;
      const rows = cfg.keep.load(o), list = listOf(o), had = new Set(list.map((u) => u.key));
      const next = list.filter((u) => {
        if (!u.stored || rows.some((r) => r.key === u.key)) return true;
        // an old row that is gone was cleared by a page opened anew, not sent or removed: the chip on screen stays
        if (old(u)) { u.stored = false; return true; }
        gone(u);
        return false;
      });
      for (const r of rows) {
        const u = next.find((x) => x.key === r.key);
        if (u && u.live) continue;
        if (!u && (had.has(r.key) || old(r))) continue;
        const fresh = fromRow(o, r, true);
        // a failure found here stands while the row says nothing new (no other name, no error): an upload cut short is not
        // going up again, and a lost file stays lost. Another tab's finish (a name) or error takes its place
        const stands = !!u?.error && !fresh.error && u.name === fresh.name;
        if (u) Object.assign(u, { name: fresh.name, error: stands ? u.error : fresh.error, uploading: !stands && fresh.uploading, url: u.url || fresh.url });
        else { next.push(fresh); if (fresh.name && !fresh.error) check(fresh); }
      }
      setList(o, next);
      if (o === owner) render();
    }
    function check(u) {
      u.checking = stillThere(u).finally(() => { u.checking = null; });
    }
    function readUrl(u) {
      const url = u.kind === "file" ? "api/upload/" + u.name.split("/").map(encodeURIComponent).join("/")
                                    : "api/upload-image/" + encodeURIComponent(u.name);
      return window.SalaHost ? window.SalaHost.on(url, u.host) : url;
    }
    // does the server still hold a kept upload? Only its "no" fails the chip: no answer says nothing of the file
    async function stillThere(u) {
      const stop = new AbortController(), late = setTimeout(() => stop.abort(), CHECK_MS);
      try {
        const r = await doFetch(readUrl(u), { method: u.host ? "GET" : "HEAD", cache: "no-store", signal: stop.signal });
        if (r.status !== 404 || u.removed) return;
        // another machine's file is asked through this server, whose 404 for a host it does not know says nothing of the file
        if (u.host && (await r.json().catch(() => ({}))).error === "unknown host") return;
        u.error = tr("app.up.server.noUpload"); u.url = "";
        changed(u.owner, u);
      } catch { /* offline: the send says it */ } finally { clearTimeout(late); stop.abort(); }
    }
    function listOf(o) {
      if (o === owner) return uploads;
      let list = shelf.get(o);
      if (!list) {
        list = ((cfg.keep && o && cfg.keep.load(o)) || []).filter((r) => !old(r)).map((r) => fromRow(o, r));
        shelf.set(o, list);
        for (const u of list) if (u.name && !u.error) check(u);
      }
      return list;
    }
    function setList(o, list) {
      if (o === owner) uploads = list; else shelf.set(o, list);
    }
    // a chip of an owner's changed: kept, and the owner's chips drawn when they are on screen
    function changed(o, u) {
      write(o, u && !u.removed ? [u] : []);
      if (o === owner) render();
    }
    // whose a file pasted or dropped now is: the one on screen, or (none yet) as a chooser's pick
    const current = () => owner || (cfg.pickOwner ? cfg.pickOwner() : owner);
    function show(o) {
      if (o !== owner) {
        const list = listOf(o);
        if (uploads.length) shelf.set(owner, uploads); else shelf.delete(owner);
        shelf.delete(o);
        owner = o;
        uploads = list;
        render();
      }
      if (o) for (const f of early.splice(0)) addAttachment(f, o);
    }

    // ---- the page: the button, its menu, the two inputs, the chips ----
    const later = !!document.querySelector("#attach");   // another composer of this document has the ids
    hostEl.insertAdjacentHTML("afterbegin",
      `<button id="attach" class="attach-btn" type="button">${ATTACH_ICON}</button>` +
      '<div id="attach-menu" class="attach-menu" role="menu">' +
      '<button type="button" role="menuitem" id="attach-photos"></button>' +
      '<button type="button" role="menuitem" id="attach-files"></button>' +
      '<button type="button" role="menuitem" id="attach-paste"></button></div>' +
      '<input id="file-input" type="file" multiple hidden>' +
      '<input id="photo-input" type="file" accept="image/*,video/*" multiple hidden>');
    const attachBtn = hostEl.querySelector("#attach"), attachMenu = hostEl.querySelector("#attach-menu");
    const fileInput = hostEl.querySelector("#file-input"), photoInput = hostEl.querySelector("#photo-input");
    const [photosItem, filesItem, pasteItem] = attachMenu.querySelectorAll('[role="menuitem"]');
    if (later) for (const n of [attachBtn, attachMenu, photosItem, filesItem, pasteItem, fileInput, photoInput]) n.removeAttribute("id");
    const chipsEl = cfg.chipsEl || (() => { const n = h("div", later ? {} : { id: "chips" }); hostEl.before(n); return n; })();
    chipsEl.classList.add("attach-chips");
    let statusEl = null;
    let slot = null;
    if (cfg.renderSend) { slot = h("span", { class: "attach-send" }); hostEl.append(slot); cfg.renderSend(slot); }

    function status(msg, kind) {
      if (cfg.onStatus) { cfg.onStatus(msg, kind); return; }
      if (!statusEl) { statusEl = h("div", { class: "attach-status", role: "status" }); chipsEl.after(statusEl); }
      statusEl.textContent = typeof msg === "function" ? msg() : msg;
      statusEl.className = "attach-status" + (kind ? " " + kind : "");
    }
    function paintLabels() {
      attachBtn.setAttribute("aria-label", tr("ui.cmp.attach")); attachBtn.title = tr("ui.cmp.attach");
      attachMenu.setAttribute("aria-label", tr("ui.cmp.menu"));
      photosItem.textContent = tr("ui.cmp.photos");
      filesItem.textContent = tr("ui.cmp.files");
      pasteItem.textContent = tr("ui.cmp.paste");
    }
    paintLabels();

    // the attach button stays usable while an upload is in flight (a second photo can be picked), busy-marked meanwhile
    function refresh() {
      const uploading = uploads.some((u) => u.uploading);
      attachBtn.disabled = isBusy();
      attachBtn.classList.toggle("busy", uploading);
      attachBtn.setAttribute("aria-busy", String(uploading));
    }

    // A file that is not an image: a chip with a generic file icon, its name, and under it its size, the
    // upload's progress while it goes up, or the error that stopped it. Progress repaints the two nodes in place
    // (paintFileChip), so a long upload does not rebuild the chip, and the remove button keeps its focus.
    function paintFileChip(u) {
      if (!u.metaEl || !u.metaEl.isConnected) return;
      const pct = u.size ? Math.min(100, Math.floor(100 * (u.loaded || 0) / u.size)) : 0;
      u.metaEl.textContent = u.error ? tr("app.up.failedMeta", { error: u.error }) : u.uploading ? tr("app.up.progress", { pct, size: humanSize(u.size) }) : humanSize(u.size);
      u.barEl.style.width = (u.uploading ? pct : 0) + "%";
    }
    function fileChip(u) {
      const name = u.fileName || tr("app.up.attached");
      // a failed one whose bytes this page still holds can go up again, unless the file itself is what is refused
      const retry = u.error && u.file && !u.final ? h("button", { type: "button", class: "fc-retry", "aria-label": tr("app.up.retry", { name }),
        text: "\u21bb", onclick: () => { const { file, owner: o } = u; removeUpload(u.id); addAttachment(file, o); } }) : null;
      u.metaEl = h("span", { class: "fc-meta" });
      u.barEl = h("span", { class: "fc-bar" });
      const chip = h("div", { class: "chip file" + (u.uploading ? " uploading" : "") + (u.error ? " failed" : "") + (retry ? " retry" : ""), role: "group",
                              "aria-label": tr("app.up.file", { name }), title: u.error ? name + ": " + u.error : name },
        fileIcon(), h("span", { class: "fc-text" }, h("span", { class: "fc-name", text: name }), u.metaEl), u.barEl, retry,
        h("button", { type: "button", "aria-label": tr("app.up.remove", { name }), text: "×", onclick: () => removeUpload(u.id) }));
      queueMicrotask(() => paintFileChip(u));  // the nodes are in the page once render has put them there
      return chip;
    }
    function render() {
      paintLabels();
      chipsEl.replaceChildren(...uploads.map((u) => u.kind === "file" || u.error || !u.url ? fileChip(u) :
        h("div", { class: "chip" + (u.uploading ? " uploading" : "") },
          h("img", { src: u.url, alt: tr("app.up.attached") }),
          h("button", { "aria-label": tr("app.up.removeImage"), text: "×", onclick: () => removeUpload(u.id) }))));
      refresh();
      if (cfg.onChange) cfg.onChange(uploads);
    }
    function removeUpload(id) {
      const u = uploads.find((x) => x.id === id);
      if (!u) return;
      gone(u);   // a file still going up stops with its chip
      if (u.url) URL.revokeObjectURL(u.url);
      uploads = uploads.filter((x) => x.id !== id);
      write(owner, [], [u.key]);
      render();
    }

    async function addImage(file, to = current()) {
      if (to == null) { early.push(file); return; }
      if (!file || !/^image\/(png|jpeg|gif|webp)$/.test(file.type)) {
        status(() => tr("app.up.notAttached", { what: file ? file.type || tr("app.up.unknownType") : tr("app.up.noFile") }), "error");
        return;
      }
      /** @type {Record<string, any>} */
      const u = made(to, { file, fileName: attachmentName(file), url: URL.createObjectURL(file), uploading: true, name: null, error: "", ...placeOf(to) });
      listOf(to).push(u);
      changed(to, u);
      try {
        const buf = await readImageBytes(file);
        if (!buf.byteLength) throw new Error(tr("app.up.imgEmpty"));
        // a File whose own size disagrees with the bytes just read (it said 0, or the first read was empty) is rebuilt from
        // those bytes, so the shrink and the upload below start from a whole file
        let send = buf.byteLength === file.size ? file : new File([buf], file.name || "image", { type: file.type });
        const fit = await fitImage(send, limits);
        if (!fit) { u.final = true; throw new Error(tr("app.up.imgTooBig", { size: humanSize(send.size), limit: humanSize(limits.perImageSource) })); }
        send = fit;
        const r = await doFetch(onHost(u, endpoint), { method: "POST", headers: { "Content-Type": send.type }, body: send })
          .catch(() => { throw new Error(tr("app.up.lost")); });   // no answer: the browser's own words stay out of the line
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.ok) { u.final = r.status === 413 || r.status === 415; throw new Error(serverWhy(r.status, d)); }
        u.name = d.name;
      } catch (e) {
        if (u.removed) return;
        u.error = e.message;
        if (u.owner === owner) status(() => tr("app.up.imgFailed", { msg: e.message }), "error");
      }
      if (u.removed) return;
      u.uploading = false;
      changed(u.owner, u);
    }

    // Any file but a png, jpeg, gif or webp goes up as the raw body of <endpoint>?name=<its name>, in an XMLHttpRequest for
    // its progress (fetch has none for an upload). The server streams it to disk and answers with the reference send takes.
    function addFile(file, to) {
      /** @type {Record<string, any>} */
      const u = made(to, { file, kind: "file", fileName: attachmentName(file), size: file.size, loaded: 0, uploading: true, name: null, error: "", ...placeOf(to) });
      listOf(to).push(u);
      const fail = (msg) => {
        if (u.removed) return;
        u.uploading = false; u.error = typeof msg === "function" ? msg() : msg; u.xhr = null;
        if (u.owner === owner) status(() => tr("app.up.failed", { name: u.fileName, msg: typeof msg === "function" ? msg() : msg }), "error");
        changed(u.owner, u);
      };
      changed(to, u);
      if (file.size > limits.perFile) { u.final = true; fail(() => tr("app.up.tooLarge", { size: humanSize(file.size), max: humanSize(limits.perFile) })); return Promise.resolve(); }
      const done = (d) => { u.name = d.name; u.uploading = false; u.xhr = null; u.loaded = u.size; if (!u.removed) changed(u.owner, u); };
      // null: aborted, by the chip's remove button or by the browser leaving the page
      return (file.size > limits.chunkOver ? sendInPieces(u, file) : sendWhole(u, file))
        .then((d) => { if (d) done(d); else fail(() => tr("app.up.interrupted")); }, (e) => { if (e) { u.final = !!e.final; fail(e.message); } });
    }
    // One request of an upload, in an XMLHttpRequest for its progress: resolves { status, d } (d the JSON answer, {} for a proxy's page),
    // rejects with Error(the words for a lost connection), and resolves null when the chip's remove button aborted it.
    function xhrSend(u, method, url, body, onProgress) {
      return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        u.xhr = xhr;
        xhr.open(method, onHost(u, url));
        if (body) xhr.setRequestHeader("Content-Type", "application/octet-stream");
        if (onProgress) xhr.upload.onprogress = (e) => onProgress(e.loaded);
        xhr.onload = () => {
          if (xhr.status === 401 && cfg.onUnauthorized) cfg.onUnauthorized();
          let d = {};
          try { d = JSON.parse(xhr.responseText); } catch (e) { /* not JSON: a proxy's page */ }
          resolve({ status: xhr.status, d });
        };
        xhr.onerror = () => reject(new Error(tr("app.up.lost")));
        xhr.onabort = () => resolve(null);
        xhr.send(body || null);
      });
    }
    const okAnswer = (r) => r.status >= 200 && r.status < 300 && r.d.ok;
    const whyNot = (r) => serverWhy(r.status, r.d);
    const refused = (r) => Object.assign(new Error(whyNot(r)), { final: r.status === 413 || r.status === 415 });
    async function sendWhole(u, file) {
      const r = await xhrSend(u, "POST", endpoint + "?name=" + encodeURIComponent(u.fileName), file, (n) => { u.loaded = n; paintFileChip(u); });
      if (!r) return null;
      if (!okAnswer(r)) throw refused(r);
      return r.d;
    }
    // A file over limits.chunkOver goes up in pieces of limits.chunkSize (a proxy in front may refuse one request over 100 MB):
    // POST <endpoint>/chunked?name=&size= opens it, PUT <endpoint>/chunked/<id>?offset= sends a piece, POST <endpoint>/chunked/<id>
    // closes it with the same answer a whole upload gets. A piece that fails on the connection is tried again from the byte the server
    // holds (GET <endpoint>/chunked/<id>), twice at most; any other refusal ends the upload and the server drops what it holds.
    async function sendInPieces(u, file) {
      const base = endpoint + "/chunked";
      const open = await xhrSend(u, "POST", base + "?name=" + encodeURIComponent(u.fileName) + "&size=" + file.size);
      if (!open) return null;
      if (!okAnswer(open)) throw refused(open);
      const url = base + "/" + open.d.id;
      let held = 0, lost = 0, aborted = false;
      try {
        while (held < file.size) {
          if (u.removed) { aborted = true; break; }   // the chip was removed between two pieces
          const end = Math.min(file.size, held + limits.chunkSize);
          let r;
          try {
            r = await xhrSend(u, "PUT", url + "?offset=" + held, file.slice(held, end), (n) => { u.loaded = held + n; paintFileChip(u); });
          } catch (e) {
            if (++lost > 2) throw e;
            const st = await xhrSend(u, "GET", url).catch(() => null);
            if (st && okAnswer(st)) held = st.d.held;
            continue;
          }
          if (!r) { aborted = true; break; }
          if (r.status === 409 && typeof r.d.held === "number" && ++lost <= 2) { held = r.d.held; continue; }
          if (!okAnswer(r)) throw refused(r);
          held = r.d.held;
          u.loaded = held; paintFileChip(u);
        }
        const fin = aborted ? null : await xhrSend(u, "POST", url);
        if (!fin) { doFetch(onHost(u, url), { method: "DELETE" }).catch(() => {}); return null; }
        if (!okAnswer(fin)) throw refused(fin);
        return fin.d;
      } catch (e) {
        doFetch(onHost(u, url), { method: "DELETE" }).catch(() => {});   // nothing partial stays on the server (an abandoned one is swept after a day)
        throw e;
      }
    }
    // A file of no type that is in fact a png, jpeg, gif or webp (told by its bytes) goes up as an image, thumbnail and all.
    // `to`: whose chip it becomes, taken when the file was chosen (the reader may move on while its bytes are read); null: not known yet
    async function addAttachment(file, to = current()) {
      if (to == null) { early.push(file); return; }
      if (cfg.onChosen) cfg.onChosen(file);
      if (listOf(to).length >= limits.maxFiles) { status(() => tr("attach.tooMany", { max: limits.maxFiles }), "error"); return; }
      if (listOf(to).reduce((n, u) => n + (u.size || 0), file.size) > limits.totalBytes) { status(() => tr("attach.totalTooBig", { max: humanSize(limits.totalBytes) }), "error"); return; }
      if (!file.type && file.size) {
        let type = "";
        try { type = await sniffImageType(file); } catch (e) { /* unreadable: it goes up as it is, and the upload says why it failed */ }
        if (type) file = new File([file], file.name || `pasted-${Date.now()}.${IMAGE_EXT[type]}`, { type });
      }
      return /^image\/(png|jpeg|gif|webp)$/.test(file.type) ? addImage(file, to) : addFile(file, to);
    }

    // ---- one gesture, one chip ----
    // Everything that can carry an image into the editable feeds addImage, and the text that comes with it stays plain:
    // 1. the paste event (a desktop paste, the Android paste menu, a keyboard's clipboard chip when Chrome delivers it so):
    //    files become chips; text with an HTML flavour goes in as its plain text; a plain-only paste is the browser's own;
    // 2. beforeinput, for an insertion that reaches the editable without a paste event (a keyboard's commitContent may
    //    arrive as insertFromPaste or insertFromDrop with a DataTransfer, an autocorrect as insertReplacementText): files
    //    become chips, HTML becomes its text; formatting commands (Ctrl+B, a format from a menu) are refused;
    // 3. an <img> that the browser put into the editable itself (its own paste of a bitmap, a keyboard's insertion): lifted
    //    out into a chip by the page's liftImage (it asks seenInEarlierLink, then addImage) and removed.
    // One gesture, one chip: these are the links of one chain (Chromium 155: the paste event, then beforeinput
    // insertFromPaste with the same files, then the <img> it inserts), and the link that attaches the files stops the
    // chain (preventDefault: no beforeinput after a prevented paste, no <img> after a prevented beforeinput). Should a
    // browser run a later link all the same, it carries the same bytes under another File object, so a later link skips
    // what an earlier link attached within the last second, by size and type (nothing else survives the new File). Only a
    // later link checks: two pastes of one image in a row are two chips, so are two <img> in one insertion.
    // The clock of that check is when the later link BEGAN, not when it finished reading its files: a clipboard image of
    // 3000 x 4000 px is encoded as a PNG of 19 MB when `files` is first read, a second or more, once for each link, and a
    // window that ran on past those reads let the second link look like a new gesture.
    // One event is one gesture on its own side as well: the files of a single paste, beforeinput or drop are one picture each,
    // so two image Files in one event that hold the same bytes (a clipboard that offers the picture twice, as image.png and as
    // another name) make one chip (distinctPictures).
    let gestures = [];  // what a link attached: [{link, size, type, at}], links 1 (paste, drop), 2 (beforeinput), 3 (<img>)
    function noteGesture(link, files) {
      const at = performance.now();
      gestures = gestures.filter((g) => at - g.at < GESTURE_MS);
      for (const f of files) gestures.push({ link, size: f.size, type: f.type, at });
    }
    function fromEarlierLink(link, f, at = performance.now()) {
      return gestures.some((g) => g.link < link && at - g.at < GESTURE_MS && g.size === f.size && (g.type === f.type || !g.type));
    }
    // An event the handlers took already (one event reaching a handler twice attaches once)
    const takenEvents = new WeakSet();
    // Attach the pictures of one event (the files are already noted as the gesture's)
    async function attachEvent(files) {
      const to = current();
      for (const f of await distinctPictures(files)) addAttachment(f, to);
    }
    // The two links an editor's handlers call; each returns true when it took the event (the caller then cancels it)
    function handlePaste(e) {
      if (takenEvents.has(e)) return true;
      const files = clipboardFiles(e.clipboardData);   // any file; an image stays a thumbnail (addAttachment)
      if (!files.length) return false;
      takenEvents.add(e);
      noteGesture(1, files); attachEvent(files);
      return true;
    }
    function handleBeforeInput(e) {
      const dt = e.dataTransfer;
      if (!dt) return false;
      if (takenEvents.has(e)) return true;
      const at = performance.now();   // when this link began: reading a big clipboard image below takes a second or more
      const files = takenFiles(dt);
      if (!files.length) return false;
      takenEvents.add(e);
      const fresh = files.filter((f) => !fromEarlierLink(2, f, at));
      noteGesture(2, files);   // all of them, those skipped too: the link after this one counts from the end of this read
      attachEvent(fresh);
      return true;
    }
    // For a plain editable (a textarea): the two links as listeners, a taken event cancelled. Returns the function that removes them.
    function bindPaste(editableEl) {
      const on = (fn) => (e) => { if (fn(e)) e.preventDefault(); };
      const paste = on(handlePaste), before = on(handleBeforeInput);
      editableEl.addEventListener("paste", paste);
      editableEl.addEventListener("beforeinput", before);
      return () => { editableEl.removeEventListener("paste", paste); editableEl.removeEventListener("beforeinput", before); };
    }

    // ---- "Paste image" in the Android attach menu ----
    // The long-press Paste of a copied screenshot did not attach on an Android phone, and what that paste delivers to the
    // page is not known without the phone (`window.__salaPasteLog` records it); this entry reads the clipboard itself, inside the tap (a user
    // gesture in a secure context, what navigator.clipboard.read() needs). One picture per ClipboardItem (the first type it
    // offers that the server takes as an image, else the first image/*), through the same addAttachment path; what an earlier link
    // attached within the last second is skipped, and the gesture is noted as link 1. A refusal, an empty clipboard and a
    // browser with no API each say so in the status line.
    const pasteTypeOf = (types) => {
      const images = types.filter((t) => /^image\//.test(t));
      return images.find((t) => IMAGE_EXT[t]) || images[0] || "";
    };
    async function pasteFromClipboard() {
      const cb = navigator.clipboard;
      if (!cb || typeof cb.read !== "function") { status(() => tr("attach.pasteUnsupported"), "error"); return; }
      let items;
      try { items = await cb.read(); } catch (e) {
        status(() => tr("attach.pasteRefused", { msg: (e && (e.name || e.message)) || "error" }), "error");
        return;
      }
      const at = performance.now();
      const files = [];
      try {
        for (const item of items) {
          const type = pasteTypeOf([...item.types]);
          if (!type) continue;
          const blob = await item.getType(type);
          files.push(new File([blob], `pasted-${Date.now()}-${files.length + 1}.${IMAGE_EXT[type] || "png"}`, { type }));
        }
      } catch (e) {
        status(() => tr("attach.pasteRefused", { msg: (e && (e.name || e.message)) || "error" }), "error");
        return;
      }
      if (!files.length) { status(() => tr("attach.pasteNone"), "error"); return; }
      const fresh = files.filter((f) => !fromEarlierLink(4, f, at));
      noteGesture(1, files);
      attachEvent(fresh);
    }

    // ---- the attach button ----
    // The attach button, for a phone where paste and drag-drop do not reach the composer: a hidden file input behind it
    // (no accept: any file, multiple; on Android the chooser offers camera, gallery and files), feeding the same
    // addAttachment path as a paste. The value is cleared after each pick, so the same photo can be chosen
    // again (a "change" would not fire for it otherwise).
    // On Android (its user agent) or any touch-first device (coarse pointer) the button opens a two-entry menu instead: "Photos and videos" opens the photo input (accept image
    // and video, which Android Chrome shows as its photo picker), "Files and camera" opens the chooser above (no accept). Every
    // other device keeps the single tap straight to the chooser. The menu closes on a tap outside, Escape, or focus leaving it.
    let openedAt = 0;     // when the chooser was opened, 0 once it answered
    let openedFor = "";   // whose chips were on screen then
    const setChoosing = (open, files = 0) => {
      openedAt = open ? Date.now() : 0;
      if (open) openedFor = owner;
      if (cfg.onChoosing) cfg.onChoosing(open, files);
    };
    const takePicks = (input) => {
      const files = [...(input.files || [])];
      input.value = "";
      // this page's own chooser: where it was opened. A file handed to the page by its host: the page says (pickOwner)
      const to = openedAt ? openedFor : cfg.pickOwner ? cfg.pickOwner() : owner;
      setChoosing(false, files.length);
      files.forEach((f) => addAttachment(f, to));
    };
    for (const input of [fileInput, photoInput]) {
      input.addEventListener("click", () => setChoosing(true));
      input.addEventListener("cancel", () => setChoosing(false));
      input.addEventListener("change", () => takePicks(input));
    }
    // Not every browser says `cancel`. The page back in front or focused, and still so a little later, with nothing chosen: there
    // is none. A page that leaves the front again in that time (a phone going on to the camera) is not taken for it
    let backTimer = 0;
    const leftFront = () => clearTimeout(backTimer);
    const backInFront = () => {
      leftFront();
      const was = openedAt;
      if (was && !document.hidden) backTimer = setTimeout(() => { if (openedAt === was && !document.hidden) setChoosing(false); }, BACK_MS);
    };
    document.addEventListener("visibilitychange", () => (document.hidden ? leftFront() : backInFront()));
    window.addEventListener("focus", backInFront);
    window.addEventListener("blur", leftFront);
    window.addEventListener("pagehide", leftFront);
    window.addEventListener("pageshow", (e) => { if (e.persisted) backInFront(); });
    // A touch-first device gets the menu: Android in the user agent, or a coarse primary pointer (a tablet whose Chrome sends a
    // desktop agent; a touchscreen laptop's primary pointer is fine, so it keeps the direct chooser).
    const wantsAttachMenu = () => /\bAndroid\b/.test(navigator.userAgent || "")
      || !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
    if (!wantsAttachMenu()) {
      attachBtn.addEventListener("click", () => { if (!isBusy()) fileInput.click(); });
    } else {
      let attachOpen = false;
      const setAttachMenu = (open) => {
        attachOpen = open;
        attachMenu.classList.toggle("on", open);
        attachBtn.setAttribute("aria-expanded", open ? "true" : "false");
      };
      const inAttach = (node) => !!node && (attachBtn.contains(node) || attachMenu.contains(node));
      attachBtn.setAttribute("aria-haspopup", "menu");
      attachBtn.setAttribute("aria-expanded", "false");
      attachBtn.addEventListener("click", () => { if (!isBusy()) setAttachMenu(!attachOpen); });
      attachMenu.addEventListener("click", (e) => {
        const item = e.target.closest('[role="menuitem"]');
        if (!item) return;
        // inside the tap: the browser allows the chooser, and the clipboard read
        if (item === pasteItem) pasteFromClipboard();
        else (item === photosItem ? photoInput : fileInput).click();
        setAttachMenu(false);
      });
      attachMenu.addEventListener("keydown", (e) => {
        const items = [...attachMenu.querySelectorAll('[role="menuitem"]')];
        const at = items.indexOf(document.activeElement);
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          items[(at + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length].focus();
        }
      });
      document.addEventListener("pointerdown", (e) => { if (attachOpen && !inAttach(e.target)) setAttachMenu(false); });
      document.addEventListener("focusout", (e) => { if (attachOpen && !inAttach(e.relatedTarget)) setAttachMenu(false); });
      document.addEventListener("keydown", (e) => {
        if (attachOpen && e.key === "Escape") { setAttachMenu(false); attachBtn.focus(); }
      });
    }

    // ---- drag and drop ----
    const dz = cfg.dropTarget;
    if (dz) {
      let dragDepth = 0;
      const takes = cfg.takesDrops || (() => true);
      dz.addEventListener("dragenter", (e) => { if (takes() && e.dataTransfer?.types?.includes("Files")) { dragDepth++; document.body.classList.add("dragging"); } });
      dz.addEventListener("dragleave", () => { if (dragDepth && !--dragDepth) document.body.classList.remove("dragging"); });
      dz.addEventListener("dragover", (e) => { if (e.dataTransfer?.types?.includes("Files")) e.preventDefault(); });
      dz.addEventListener("drop", (e) => {
        dragDepth = 0; document.body.classList.remove("dragging");
        const files = [...(e.dataTransfer?.files || [])];
        if (!files.length || takenDrops.has(e)) return;
        e.preventDefault();   // attached or not, the browser never opens the file in place of the page
        if (!takes()) return;
        takenDrops.add(e); noteGesture(1, files); files.forEach((f) => addAttachment(f));
      });
    }

    return {
      limits,
      getUploads: () => uploads,
      clear() {
        const was = uploads;
        uploads = [];
        was.forEach((u) => { u.removed = true; });
        write(owner, [], was.map((u) => u.key));
        render();
      },
      add(files) { return Promise.all([...files].map((f) => addAttachment(f))); },
      isUploading: () => uploads.some((u) => u.uploading),
      hasFailed: () => uploads.some((u) => u.error),
      // any chip of any owner, or a file still held for one
      any: () => !!(uploads.length || early.length) || [...shelf.values()].some((list) => list.length),
      choosing: () => !!openedAt && Date.now() - openedAt < CHOOSE_MAX_MS,
      // a file of this page's still going up, or held for an owner: a reload would lose it
      working: () => !!early.length || [uploads, ...shelf.values()].some((list) => list.some((u) => u.live && u.uploading)),
      // kept uploads on screen that the server has not answered for yet; `checked` resolves when it has
      checking: () => uploads.some((u) => u.checking),
      checked: () => Promise.all(uploads.map((u) => u.checking)),
      sync(o) { for (const x of o ? [o] : [owner, ...shelf.keys()]) syncList(x); },
      // every chip of every owner is let go, the store untouched (the page clears it: a sign-out)
      forgetAll() {
        for (const list of [uploads, ...shelf.values()]) list.forEach(gone);
        uploads = []; shelf.clear(); early.length = 0;
        render();
      },
      show,
      // every owner's chips written out again; false when one could not be
      keepAll: () => [owner, ...shelf.keys()].map((o) => write(o, listOf(o).filter((u) => u.live))).every(Boolean),
      // `from` is now called `to` (a renamed session): its chips go with it
      move(from, to) {
        const moved = listOf(from);
        if (!moved.length) return;
        const list = listOf(to), keys = moved.map((u) => u.key);
        setList(from, []);
        write(from, [], keys);
        for (const u of moved) Object.assign(u, { owner: to, session: placeOf(to).session, stored: false });
        setList(to, list.concat(moved));
        write(to, moved);
        if (openedFor === from) openedFor = to;
        if (from === owner || to === owner) render();
      },
      // already uploaded entries (a message taken back into the composer, a sign-in reload of an earlier build): {name, url} for
      // an image, {kind: "file", name, fileName, size} for a file. One the owner holds already is not attached twice
      restore(entries, to = owner) {
        const list = listOf(to), held = new Set(list.map((u) => u.name)), added = [];
        for (const e of entries) {
          if (held.has(e.name)) continue;
          held.add(e.name);
          added.push(made(to, { uploading: false, error: "", ...e }));
        }
        if (!added.length) return;
        list.push(...added);
        write(to, added);
        if (to === owner) render();
      },
      render, refresh, bindPaste, pasteFromClipboard, handlePaste, handleBeforeInput, addImage,
      seenInEarlierLink: (link, f, at) => fromEarlierLink(link, f, at),
    };
  }

  window.SalaAttach = { create, humanSize, fileIcon, isVideoName, uploadUrl, videoCard, fileLink, uploadNode, clipboardFiles, clipboardImages, sniffImageType, IMAGE_EXT };
})();
