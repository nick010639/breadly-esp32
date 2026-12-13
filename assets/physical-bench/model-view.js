(() => {
  const el = id => document.getElementById(id);
  const view = el("model-view"), canvas = el("bench-canvas");
  const toggle = el("fullscreen");
  const facts = el("model-facts"), factsToggle = el("facts-toggle");
  function showFacts(open) {
    if (!facts) return;
    facts.hidden = !open;
    factsToggle.setAttribute("aria-expanded", String(open));
  }
  if (factsToggle) factsToggle.onclick = () => showFacts(facts.hidden);
  function fullState() {
    const expanded = !!document.fullscreenElement || view.classList.contains("is-expanded");
    toggle.textContent = expanded ? "退出全屏" : "全屏";
    toggle.setAttribute("aria-pressed", String(expanded));
  }
  toggle.onclick = async () => {
    if (view.classList.contains("is-expanded")) view.classList.remove("is-expanded");
    else if (document.fullscreenElement) await document.exitFullscreen();
    else {
      try { await view.requestFullscreen(); }
      catch { view.classList.add("is-expanded"); }
    }
    fullState();
  };
  document.addEventListener("fullscreenchange", fullState);
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      view.classList.remove("is-expanded");
      if (facts && !facts.hidden) { showFacts(false); factsToggle.focus(); }
      fullState();
    }
  });
  fullState();
  try {
    const project = JSON.parse(el("experiment").textContent);
    const T = BenchThree, model = makeModel(BenchParts, project);
    if (!model?.isObject3D) throw Error("makeModel must return a THREE.Object3D");
    model.updateMatrixWorld(true);
    const physicalParts = project.parts.filter(part => !part.onboard);
    for (const part of physicalParts) {
      const body = model.getObjectByName(part.id + "-body") || model.getObjectByName(part.id);
      BenchParts.checkBodyDimensions(body || (physicalParts.length === 1 ? model : null), part);
    }
    const bounds = new T.Box3().setFromObject(model);
    if (bounds.isEmpty()) throw Error("The model contains no visible geometry");
    const center = bounds.getCenter(new T.Vector3()), size = bounds.getSize(new T.Vector3());
    const radius = Math.max(.01, size.length() / 2);
    const scene = new T.Scene();
    scene.background = new T.Color(0xefeee7);
    const root = new T.Group();
    root.add(model); root.position.set(-center.x, -bounds.min.y, -center.z); scene.add(root);
    root.traverse(mesh => { if (mesh.isMesh) { mesh.receiveShadow = true; mesh.castShadow = true; } });
    const renderer = new T.WebGLRenderer({canvas, antialias:true});
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFSoftShadowMap;
    scene.add(new T.HemisphereLight(0xfffcf4, 0xbcb9ae, 2.0));
    const key = new T.DirectionalLight(0xfff5e9, 2.0);
    key.position.set(-1.5*radius, 2.6*radius, 1.5*radius);
    key.castShadow = true; key.shadow.mapSize.set(1024,1024);
    Object.assign(key.shadow.camera, {left:-1.8*radius,right:1.8*radius,top:1.8*radius,bottom:-1.8*radius,near:radius*.02,far:radius*9});
    key.shadow.bias = -.0003; key.shadow.normalBias = radius*.001;
    scene.add(key);
    const fill = new T.DirectionalLight(0xe5edff, .8); fill.position.set(2,2,-2); scene.add(fill);
    const floor = new T.Mesh(new T.PlaneGeometry(radius*12,radius*12),new T.ShadowMaterial({color:0x39342b,opacity:.17}));
    floor.rotation.x = -Math.PI/2; floor.position.y = -radius*.005; floor.receiveShadow = true; scene.add(floor);
    const camera = new T.PerspectiveCamera(36,1,radius*.008,radius*50);
    const controls = new T.OrbitControls(camera,canvas);
    controls.enablePan = false; controls.minDistance = radius*.28; controls.maxDistance = radius*18;
    const focus = new T.Vector3(0,size.y*.5,0);
    const home = new T.Vector3(.33,1.05,1.27).normalize();
    let fitDistance = 0, scheduled = false;
    function paint() {
      scheduled = false; floor.visible = camera.position.y > 0;
      renderer.render(scene,camera);
    }
    function redraw() { if (!scheduled) { scheduled = true; requestAnimationFrame(paint); } }
    function reset() {
      controls.target.copy(focus); camera.position.copy(focus).addScaledVector(home,fitDistance);
      controls.update(); redraw();
    }
    function resize() {
      const width = canvas.clientWidth, height = canvas.clientHeight;
      if (!width || !height) return;
      renderer.setSize(width,height,false); camera.aspect = width/height;
      const halfAngle = T.MathUtils.degToRad(camera.fov/2);
      const vertical = Math.tan(halfAngle), horizontal = vertical*camera.aspect;
      const next = radius/Math.sin(Math.atan(Math.min(vertical,horizontal)))*1.06;
      if (fitDistance) {
        camera.position.sub(controls.target).multiplyScalar(next/fitDistance).add(controls.target);
        fitDistance = next; controls.update();
      } else { fitDistance = next; reset(); }
      camera.updateProjectionMatrix(); redraw();
    }
    controls.addEventListener("change",redraw);
    new ResizeObserver(resize).observe(view); el("reset").onclick = reset; resize();
  } catch (err) {
    console.error(err); el("reset").disabled = true;
    const note = el("render-note"); note.hidden = false;
    note.dataset.reason = err.message;
    note.textContent = "三维模型未能显示。";
  }
})();
