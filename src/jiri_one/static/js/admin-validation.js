(function () {
  const requiredFields = 'input[required]:not([type="hidden"]), select[required], textarea[required], trix-editor[required]';

  function isEmpty(field) {
    if (field.matches(":disabled")) return false;
    if (field.matches("trix-editor")) {
      if (field.editor) {
        const document = field.editor.getDocument();
        return document.toString().replace(/\u200b/g, "").trim() === "" && document.getAttachments().length === 0;
      }
      const input = document.getElementById(field.getAttribute("input"));
      return !input || input.value.trim() === "";
    }
    if (field.type === "checkbox" || field.type === "radio") return field.validity.valueMissing;
    if (field.matches("select[multiple]")) {
      return !Array.from(field.selectedOptions).some(option => option.value !== "");
    }
    return field.value.trim() === "";
  }

  function update(row) {
    if (!row) return;
    const fields = Array.from(row.querySelectorAll(requiredFields));
    row.classList.toggle("required-empty", fields.some(isEmpty));
  }

  function updateFromEvent(event) {
    update(event.target.closest(".form-row"));
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".form-row").forEach(update);
    // Related-object popups notify the parent select through jQuery.
    if (window.django && window.django.jQuery) {
      window.django.jQuery(document).on("change.adminRequired", "select[required]", updateFromEvent);
    }
  });

  ["input", "change", "trix-initialize", "trix-change"].forEach(function (name) {
    document.addEventListener(name, updateFromEvent);
  });
  document.addEventListener("invalid", updateFromEvent, true);
})();
