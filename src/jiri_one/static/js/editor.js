// The blog's version of django-prose's editor.js (2.1.0, MIT, withlogicco/django-prose).
// Trix silently omits pending attachments from saved posts.
(function () {
  const MAX_BYTES = 30 * 1024 * 1024; // Match the server's UPLOAD_MAX_BYTES limit.

  function fail(attachment, message) {
    attachment.remove();
    window.alert(message);
  }

  function upload(host, attachment) {
    const data = new FormData();
    data.append("file", attachment.file);
    data.append("Content-Type", attachment.file.type);
    data.append("csrfmiddlewaretoken", document.querySelector("input[name=csrfmiddlewaretoken]").value);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", host, true);
    xhr.upload.addEventListener("progress", function (event) {
      attachment.setUploadProgress((event.loaded / event.total) * 100);
    });
    xhr.addEventListener("load", function () {
      if (xhr.status === 201) {
        const url = JSON.parse(xhr.response).url;
        attachment.setAttributes({ url: url, href: url });
        return;
      }
      let message = "Soubor " + attachment.file.name + " se nenahrál (HTTP " + xhr.status + ").";
      try {
        message = JSON.parse(xhr.response).error || message;
      } catch (error) {
        // Expired sessions can return HTML login pages.
      }
      fail(attachment, message);
    });
    xhr.addEventListener("error", function () {
      fail(attachment, "Soubor " + attachment.file.name + " se nenahrál, server neodpověděl.");
    });
    xhr.send(data);
  }

  function initializeEditors() {
    document.querySelectorAll(".django-prose-editor:not(.initialized)").forEach(function (editor) {
      editor.addEventListener("trix-file-accept", function (event) {
        if (event.file && event.file.size > MAX_BYTES) {
          event.preventDefault();
          window.alert("Soubor " + event.file.name + " je větší než 30 MB, ten editor nenahraje.");
        }
      });
      editor.addEventListener("trix-attachment-add", function (event) {
        if (event.attachment.file) {
          upload(editor.dataset.uploadAttachmentUrl, event.attachment);
        }
      });
      editor.classList.add("initialized");
    });
  }

  // https://github.com/withlogicco/django-prose/issues/100
  function patchTrixEditorWithNameSetter() {
    Object.defineProperty(window.Trix.elements.TrixEditorElement.prototype, "name", {
      get() {
        return this.inputElement?.name;
      },
      set(value) {
        this.inputElement.name = value;
      },
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initializeEditors();
    patchTrixEditorWithNameSetter();
  });

  window.djangoProse = window.djangoProse || {};
  window.djangoProse.initializeEditors = initializeEditors;
})();
