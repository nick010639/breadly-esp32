(() => {
  const config = JSON.parse(document.getElementById("experiment").textContent).flash;
  const get = id => document.getElementById(id);
  const open = get("flash-open"), start = get("flash-start"), dialog = get("flash-dialog");
  const status = get("flash-status"), detail = get("flash-detail");
  let images = [], revision = 0, busy = false;
  async function sha(bytes) {
    const hash = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, "0")).join("");
  }
  async function checked(bytes, address, digest) {
    if (!bytes.length || !Number.isSafeInteger(address) || address < 0 ||
        address % 4096 || address + bytes.length > config.flashBytes || await sha(bytes) !== digest)
      throw Error("镜像位置、长度或 SHA-256 校验未通过。请重新取得本项目的完整 HTML。");
    return {bytes, address, digest};
  }
  async function prepare() {
    const id = ++revision;
    images = []; start.disabled = true; detail.textContent = "";
    if (!config.images?.length) { detail.textContent = "缺少内嵌固件。"; return; }
    try {
      const verified = await Promise.all(config.images.map(p =>
        checked(Uint8Array.from(atob(p.bytes), c => c.charCodeAt(0)), p.offset, p.sha256)));
      if (id !== revision) return;
      images = verified; start.disabled = false; detail.textContent = "固件校验通过。";
    } catch (error) { if (id === revision) detail.textContent = error.message; }
  }
  if (!window.isSecureContext || !navigator.serial) {
    open.disabled = true; status.textContent = "请用支持串口的桌面 Chrome 或 Edge 打开此 HTML。"; return;
  }
  open.onclick = () => { dialog.showModal(); prepare(); };
  get("flash-cancel").onclick = () => dialog.close();
  start.onclick = async () => {
    if (busy || !images.length) return;
    busy = true; open.disabled = true; start.disabled = true; dialog.close();
    let transport, wrote = false;
    try {
      const port = await navigator.serial.requestPort();
      if (port.readable || port.writable) throw Error("串口已被占用。关闭占用它的串口监视器，再点「烧录固件」。");
      const kit = getFlashTools();
      transport = new kit.Transport(port);
      const loader = new kit.ESPLoader({transport, baudrate:115200, romBaudrate:115200,
        terminal:{clean(){},write(){},writeLine(){}}});
      status.textContent = "正在核对目标板…"; await loader.main();
      if (loader.chip?.CHIP_NAME !== config.chip)
        throw Error("芯片或容量与目标板不符。请选择本页标注的目标板和下载接口。");
      const flashId = await loader.readFlashId();
      const capacityCode = (flashId >>> 16) & 0xff;
      if (!Number.isInteger(flashId) || capacityCode < 0x12 || capacityCode > 0x19 ||
          2 ** capacityCode !== config.flashBytes)
        throw Error("芯片或容量与目标板不符。请选择本页标注的目标板和下载接口。");
      const fileArray = images.map(({address,bytes}) => {
        const chunks = [];
        for(let i=0;i<bytes.length;i+=8192) chunks.push(String.fromCharCode(...bytes.subarray(i,i+8192)));
        return {address, data:chunks.join("")};
      });
      await loader.writeFlash({fileArray, flashMode:"keep", flashFreq:"keep", flashSize:"keep", eraseAll:false, compress:true,
        reportProgress(i, done, size){status.textContent = "写入 "+(i+1)+"/"+images.length+" · "+Math.floor(done*100/size)+"%";}});
      status.textContent = "正在回读校验…";
      for (const img of images) {
        const read = await loader.readFlash(img.address, img.bytes.length);
        if (await sha(read.slice(0,img.bytes.length)) !== img.digest) throw Error("回读校验失败。重新连接该开发板，再点「烧录固件」。");
      }
      wrote = true;
      window.dispatchEvent(new Event("bench-verified"));
      await loader.hardReset(); status.textContent = "烧录完成，已校验并复位。";
    } catch (error) {
      let message = "烧录未完成 · " + error.message;
      if (wrote) message = "烧录已校验，请按 RST 复位。";
      else if (error.name === "NotFoundError") message = "已取消选择设备。";
      else if (error.name === "SecurityError") message = "此窗口没有串口权限，请在桌面浏览器单独打开。";
      else if (/networkerror|failed to open|access denied/i.test(error.name + " " + error.message))
        message += " 关闭占用串口的程序，重新连接下载口后再试。";
      else if (/failed to connect|timed? ?out|timeout|no serial data/i.test(error.message))
        message += " 重新连接本页标注的下载口，再点「烧录固件」。";
      status.textContent = message;
    } finally {
      try { if (transport?.device?.readable || transport?.device?.writable) await transport.disconnect(); }
      catch { status.textContent += " 请重新插拔 USB 线。"; }
      open.disabled = false; busy = false;
    }
  };
})();
