/* F(1Y)apping — article editor: Editor.js body, Cropper.js cover (16:9), tag filter, local time.
   The server checks everything again; this file only makes writing pleasant. */
(() => {
  "use strict";
  const form = document.getElementById("article-form");
  if (!form) return;
  const ru = document.documentElement.lang !== "en";
  const csrf = form.querySelector("[name=csrfmiddlewaretoken]").value;
  const bodyInput = form.querySelector("[name=body]");
  const errorBox = document.getElementById("js-error");

  const showError = (text) => {
    errorBox.textContent = text;
    errorBox.hidden = !text;
    if (text) errorBox.scrollIntoView({ block: "center", behavior: "smooth" });
  };

  // ---------- Editor.js ----------
  let data = {};
  try { data = JSON.parse(bodyInput.value || "{}"); } catch (e) { data = {}; }
  const holder = document.getElementById("editorjs");
  const editor = new EditorJS({
    holder,
    data: data.blocks ? data : undefined,
    placeholder: holder.dataset.placeholder,
    minHeight: 160,
    tools: {
      header: { class: Header, inlineToolbar: true, config: { levels: [2, 3, 4], defaultLevel: 2 } },
      list: { class: EditorjsList, inlineToolbar: true, config: { defaultStyle: "unordered" } },
      quote: { class: Quote, inlineToolbar: true },
      image: {
        class: ImageTool,
        config: {
          endpoints: { byFile: form.dataset.uploadUrl },
          field: "image",
          types: "image/jpeg,image/png,image/webp",
          additionalRequestHeaders: { "X-CSRFToken": csrf },
          captionPlaceholder: ru ? "Подпись к картинке (обязательно)" : "Caption (required)",
          buttonContent: ru ? "Выбрать картинку" : "Choose a picture",
          features: { border: false, background: false, caption: true, stretch: true },
        },
      },
    },
    i18n: ru ? {
      messages: {
        ui: {
          blockTunes: { toggler: { "Click to tune": "Настроить", "or drag to move": "или перетащить" } },
          inlineToolbar: { converter: { "Convert to": "Превратить в" } },
          toolbar: { toolbox: { Add: "Добавить" } },
          popover: { Filter: "Поиск", "Nothing found": "Ничего не найдено" },
        },
        toolNames: {
          Text: "Текст", Heading: "Подзаголовок", "Unordered List": "Список", "Ordered List": "Нумерованный список",
          Quote: "Цитата", Image: "Картинка", Bold: "Жирный", Italic: "Курсив", Link: "Ссылка",
        },
        tools: {
          link: { "Add a link": "Вставьте ссылку" },
          image: { Caption: "Подпись", "Select an Image": "Выбрать картинку", "Stretch image": "На всю ширину" },
          quote: { "Enter a quote": "Цитата", "Enter a caption": "Кто сказал" },
        },
        blockTunes: {
          delete: { Delete: "Удалить", "Click to delete": "Нажмите ещё раз" },
          moveUp: { "Move up": "Выше" },
          moveDown: { "Move down": "Ниже" },
        },
      },
    } : undefined,
  });

  const plain = (html) => {
    const d = document.createElement("div");
    d.innerHTML = html || "";
    return d.textContent.trim();
  };

  // ---------- Cover: pick a 16:9 frame ----------
  const coverInput = form.querySelector("[name=cover]");
  const cropBox = form.querySelector(".crop");
  const cropImg = document.getElementById("crop-img");
  const coverNow = form.querySelector(".cover-now");
  const setCrop = (d) => ["x", "y", "w", "h"].forEach((k, i) => {
    form.querySelector(`[name=crop_${k}]`).value = d ? Math.round([d.x, d.y, d.width, d.height][i]) : "";
  });
  let cropper = null;
  if (coverInput && window.Cropper) {
    coverInput.addEventListener("change", () => {
      const file = coverInput.files[0];
      if (cropper) { cropper.destroy(); cropper = null; }
      setCrop(null);
      if (!file) { cropBox.hidden = true; return; }
      if (file.size > 10 * 1024 * 1024) {
        showError(ru ? "Файл больше 10 МБ." : "The file is over 10 MB.");
        coverInput.value = "";
        return;
      }
      showError("");
      cropImg.src = URL.createObjectURL(file);
      cropBox.hidden = false;
      if (coverNow) coverNow.hidden = true;
      cropper = new Cropper(cropImg, {
        aspectRatio: 16 / 9, viewMode: 1, autoCropArea: 1, zoomable: false, background: false,
        crop: (e) => setCrop(e.detail),
      });
    });
  }

  // ---------- Tags: filter the chips as you type ----------
  const filter = document.getElementById("tag-filter");
  if (filter) {
    filter.addEventListener("input", () => {
      const q = filter.value.trim().toLowerCase();
      form.querySelectorAll(".tags-box .chip").forEach((chip) => {
        chip.hidden = q && !chip.textContent.toLowerCase().includes(q) && !chip.querySelector("input").checked;
      });
    });
  }

  // ---------- Publish time: the author types local time, the server gets UTC ----------
  const when = form.querySelector("[name=publish_at]");
  const pad = (n) => String(n).padStart(2, "0");
  const toLocalInput = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  if (when && when.value) {
    const d = new Date(when.value + "Z");  // the server renders UTC
    if (!isNaN(d)) when.value = toLocalInput(d);
  }

  // ---------- Save: collect the body, insist on captions ----------
  let sending = false;
  form.addEventListener("submit", async (e) => {
    if (sending) return;
    e.preventDefault();
    const action = e.submitter ? e.submitter.value : "save";
    let saved;
    try { saved = await editor.save(); } catch (err) { showError(String(err)); return; }
    holder.querySelectorAll(".need-caption").forEach((el) => el.classList.remove("need-caption"));
    const missing = saved.blocks
      .map((b, i) => (b.type === "image" && !plain(b.data.caption) ? i : -1))
      .filter((i) => i >= 0);
    if (missing.length) {
      missing.forEach((i) => editor.blocks.getBlockByIndex(i)?.holder.classList.add("need-caption"));
      showError(form.dataset.msgCaption);
      return;
    }
    bodyInput.value = JSON.stringify({ blocks: saved.blocks });
    const add = (name, value) => {
      const input = document.createElement("input");
      input.type = "hidden"; input.name = name; input.value = value;
      form.append(input);
    };
    if (when && when.value) {
      const d = new Date(when.value);  // local time → UTC (a datetime-local input cannot hold a zone)
      if (!isNaN(d)) { when.removeAttribute("name"); add("publish_at", d.toISOString()); }
    }
    add("action", action);
    form.querySelectorAll("button[name=action]").forEach((b) => { b.disabled = true; });
    sending = true;
    form.submit();
  });
})();
