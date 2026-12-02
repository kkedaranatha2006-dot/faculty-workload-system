document.addEventListener("DOMContentLoaded", function () {
    const roleInputs = document.querySelectorAll('input[name="role"]');
    const identifierLabel = document.getElementById("login-identifier-label");
    const identifierInput = document.getElementById("username");

    function updateLoginIdentifier() {
        if (!identifierLabel || !identifierInput) return;
        const selectedRole = document.querySelector('input[name="role"]:checked');
        const isHod = selectedRole && selectedRole.value === "HOD";
        identifierLabel.textContent = isHod ? "Gmail address" : "Username";
        identifierInput.placeholder = isHod ? "Enter your Gmail address" : "Enter your username";
        identifierInput.type = isHod ? "email" : "text";
    }

    roleInputs.forEach(input => input.addEventListener("change", updateLoginIdentifier));
    updateLoginIdentifier();

    const forms = document.querySelectorAll("form");
    forms.forEach(form => {
        form.addEventListener("submit", function () {
            const button = form.querySelector('button[type="submit"]');
            if (button) {
                const originalText = button.textContent;
                button.disabled = true;
                button.textContent = "Please wait...";
                setTimeout(() => {
                    button.disabled = false;
                    button.textContent = originalText;
                }, 4000);
            }
        });
    });
});

// College branding is saved in this browser for the mini-project demo.
function loadBranding() {
    const name = localStorage.getItem('collegeName');
    const logo = localStorage.getItem('collegeLogo');
    const nameEl = document.getElementById('collegeName');
    const logoEl = document.getElementById('collegeLogo');
    const defaultLogo = document.getElementById('defaultLogo');
    const input = document.getElementById('collegeNameInput');
    if (nameEl && name) nameEl.textContent = name;
    if (input && name) input.value = name;
    if (logoEl && logo) {
        logoEl.src = logo;
        logoEl.hidden = false;
        if (defaultLogo) defaultLogo.hidden = true;
    }
}

function saveBranding() {
    const input = document.getElementById('collegeNameInput');
    const fileInput = document.getElementById('logoInput');
    if (input && input.value.trim()) {
        localStorage.setItem('collegeName', input.value.trim());
    }
    if (fileInput && fileInput.files && fileInput.files[0]) {
        const reader = new FileReader();
        reader.onload = () => {
            localStorage.setItem('collegeLogo', reader.result);
            loadBranding();
            alert('College branding saved!');
        };
        reader.readAsDataURL(fileInput.files[0]);
    } else {
        loadBranding();
        alert('College name saved!');
    }
}

document.addEventListener('DOMContentLoaded', loadBranding);
