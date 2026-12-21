function setupGuide(onFinish) {
  const element = (id) => document.getElementById("guide" + (id ? "-" + id : ""));
  const dialog = element();
  const key = "carekoala-setup-v1";
  const steps = [
    {
      image: "pc",
      title: "Choose what to check",
      body: "Check a screenshot yourself, or turn on real mode to check all PC screens in the background. Screenshots and recognized text stay on this PC.",
      tip: "Agree on monitoring with everyone who uses this PC. You can pause it from Overview.",
    },
    {
      image: "pair",
      title: "Pair a guardian phone",
      body: "On this PC, create a QR code. In CareKoala Guardian on Android, choose Add person and scan it. Check the guardian’s name before you approve.",
      tip: "Pairing remotely? Share the private code with your guardian only. It expires in 10 minutes.",
    },
    {
      image: "alert",
      title: "Test alerts before you start",
      body: "Allow notifications on the phone. From Guardian on this PC, send a test notification and confirm it arrived. Encrypted alerts use ntfy.sh and need internet.",
      tip: "In real mode, scores of 6–7 alert your guardian. At 8 or higher the PC also pauses until your guardian unlocks it. Keep the phone available.",
    },
  ];
  let index = 0;
  let opened = false;

  function showStep(next) {
    index = next;
    const step = steps[index];
    element("picture").src = "guide_" + step.image + ".svg";
    element("step").textContent = `Setup · ${index + 1} of ${steps.length}`;
    element("progress").setAttribute("aria-valuenow", String(index + 1));
    [...element("progress").children].forEach((bar, i) =>
      bar.classList.toggle("filled", i <= index),
    );
    for (const field of ["title", "body", "tip"])
      element(field).textContent = step[field];
    element("back").hidden = index === 0;
    element("next").textContent = index === steps.length - 1 ? "Open Guardian" : "Next";
    dialog.scrollTop = 0;
    if (dialog.open && index === 0) element("next").focus({preventScroll: true});
  }

  function open() {
    opened = true;
    showStep(0);
    dialog.showModal();
  }
  element("open").addEventListener("click", open);
  element("skip").addEventListener("click", () => dialog.close());
  element("back").addEventListener("click", () => showStep(index - 1));
  element("next").addEventListener("click", () => {
    if (index < steps.length - 1) return showStep(index + 1);
    dialog.close();
    onFinish();
  });
  dialog.addEventListener("close", () => {
    try {
      localStorage.setItem(key, "done");
    } catch {
      // The guide remains available in sessions without persistent storage.
    }
  });

  return function offerGuide(settings, pairing) {
    if (opened || !settings || !pairing || settings.paired || settings.auto?.running ||
        settings.startAtLogin || settings.resumeReal || settings.fingerprint ||
        pairing.code || pairing.phase === "confirm" ||
        document.getElementById("page-home").hidden) return;
    try {
      if (localStorage.getItem(key) === "done") return;
    } catch {
      return;
    }
    open();
  };
}
