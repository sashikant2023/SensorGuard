(() => {
    const sidebar = document.getElementById("sidebar");
    const toggle = document.getElementById("sidebar-toggle");
    const backdrop = document.getElementById("sidebar-backdrop");

    if (!sidebar || !toggle || !backdrop) return;

    const closeSidebar = () => {
        sidebar.classList.add("-translate-x-full");
        backdrop.classList.add("hidden");
    };

    toggle.addEventListener("click", () => {
        sidebar.classList.toggle("-translate-x-full");
        backdrop.classList.toggle("hidden");
    });

    backdrop.addEventListener("click", closeSidebar);
})();
