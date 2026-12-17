document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("#register-form");
  if (form) {
    const password = document.querySelector("#password");
    const confirm = document.querySelector("#confirm-password");
    const message = document.querySelector("#password-message");
    const check = () => {
      const match = !confirm.value || password.value === confirm.value;
      confirm.setCustomValidity(match ? "" : "Passwords do not match.");
      message.textContent = confirm.value ? (match ? "Passwords match." : "Passwords do not match.") : "";
      message.style.color = match ? "#16805d" : "#b33c3c";
    };
    password.addEventListener("input", check);
    confirm.addEventListener("input", check);
    form.addEventListener("submit", e => { check(); if (!form.checkValidity()) { e.preventDefault(); form.reportValidity(); } });
  }
  document.querySelectorAll("form[data-confirm]").forEach(form => {
    form.addEventListener("submit", e => { if (!confirm(form.dataset.confirm || "Are you sure?")) e.preventDefault(); });
  });
});
