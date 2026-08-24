"""Assemble a normalized master through lossless per-shot staging."""
import json
import os
import subprocess
import threading
import time


_MASTER_STALL_TIMEOUT_SECONDS = 180.0
_MASTER_WATCH_INTERVAL_SECONDS = 5.0


def _kill_process(process):
    """Best-effort termination used only when master assembly cannot progress."""
    if process is None:
        return
    try:
        if process.poll() is None:
            process.terminate()
    except Exception:  # noqa: BLE001
        pass
    try:
        process.wait(timeout=2.0)
    except Exception:  # noqa: BLE001
        pass
    try:
        if process.poll() is None:
            process.kill()
    except Exception:  # noqa: BLE001
        pass
    try:
        process.wait(timeout=5.0)
    except Exception:  # noqa: BLE001
        pass


class _MasterAssemblyWatchdog:
    """Stops active FFmpeg processes when the byte pump stops making progress."""

    def __init__(self, timeout=_MASTER_STALL_TIMEOUT_SECONDS,
                 interval=_MASTER_WATCH_INTERVAL_SECONDS):
        self.timeout = max(0.01, float(timeout))
        self.interval = max(0.01, min(float(interval), self.timeout))
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None
        self._processes = ()
        self._last_progress = time.monotonic()
        self._timed_out = False

    @property
    def timed_out(self):
        with self._lock:
            return self._timed_out

    def start(self, *processes):
        with self._lock:
            if self._thread is not None:
                raise RuntimeError("master assembly watchdog already started")
            self._processes = tuple(p for p in processes if p is not None)
            self._last_progress = time.monotonic()
            self._thread = threading.Thread(
                target=self._monitor,
                daemon=True,
                name="multishot-advance-master-watchdog")
            thread = self._thread
        thread.start()

    def track(self, *processes):
        """Replace the active process set and start a fresh progress window."""
        with self._lock:
            if self._timed_out:
                return
            self._processes = tuple(p for p in processes if p is not None)
            self._last_progress = time.monotonic()

    def touch(self):
        """Record a successful read or write through the assembly pipeline."""
        with self._lock:
            if not self._timed_out:
                self._last_progress = time.monotonic()

    def abort(self):
        with self._lock:
            processes = self._processes
        for process in processes:
            _kill_process(process)

    def stop(self):
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        with self._lock:
            self._processes = ()

    def _monitor(self):
        while not self._stop_event.wait(self.interval):
            with self._lock:
                stalled = time.monotonic() - self._last_progress > self.timeout
                if not stalled:
                    continue
                self._timed_out = True
                processes = self._processes
            for process in processes:
                _kill_process(process)
            return


def _ffmpeg():
    import shutil
    p = shutil.which("ffmpeg")
    if p:
        return p
    # KursatAs 2026-08-23: Portable installs usually expose FFmpeg through
    # imageio-ffmpeg rather than PATH.
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        pass
    raise RuntimeError(
        "low_ram_master needs ffmpeg: none on PATH and imageio-ffmpeg is not "
        "importable. `pip install imageio-ffmpeg` (ComfyUI normally installs "
        "it) or turn low_ram_master off.")


class ShotStreamAssembler:
    """Accumulates shots on disk instead of in RAM."""

    def __init__(self, out_dir, output_dir=None, fps=24):
        # KursatAs 2026-08-23: Use a unique stage directory for concurrent runs.
        import tempfile
        # KursatAs 2026-08-23: Resolve FFmpeg before sampling permits fallback.
        self.ffmpeg = _ffmpeg()
        os.makedirs(out_dir, exist_ok=True)
        out_dir = tempfile.mkdtemp(prefix="stage_", dir=out_dir)
        self.dir = out_dir
        # KursatAs 2026-08-24: Keep the final master beside its project while
        # lossless staging remains isolated below a disposable subdirectory.
        self.output_dir = os.path.abspath(output_dir or os.path.dirname(out_dir))
        self.fps = float(fps)
        self.shots = []
        self.luma = []
        self.std = []
        # KursatAs 2026-08-23: Defer one shot so join blending can edit its tail.
        self.pending = None
        # KursatAs 2026-08-23: Aborted sampling removes temps, while failures
        # during finalization retain them for recovery.
        self._finalized = False

    def add(self, imgs):
        """Deferred staging: stash this shot, stage the previous one."""
        prev, self.pending = self.pending, imgs
        if prev is not None:
            self._stage(prev)

    def _stage(self, imgs):
        """imgs: [T,H,W,C] float 0..1 on CPU. Writes lossless, keeps stats."""
        import torch
        t, h, w, _ = imgs.shape
        path = os.path.join(self.dir, "shot_%03d.mkv" % len(self.shots))
        cmd = [self.ffmpeg, "-y", "-v", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "%dx%d" % (w, h), "-r", "%.6f" % self.fps,
               "-i", "-",
               "-c:v", "libx264", "-qp", "0", "-preset", "veryfast",
               "-pix_fmt", "yuv444p", path]
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE)
        watchdog = _MasterAssemblyWatchdog()
        watchdog.start(proc)
        return_code = None
        stderr = b""
        failure = None
        try:
            # KursatAs 2026-08-24: A completed pipe write is real staging
            # progress; tensor conversion alone must not conceal a stalled FFmpeg.
            for i in range(0, t, 32):
                chunk = (imgs[i:i + 32].clamp(0, 1) * 255).round().to(
                    torch.uint8)
                proc.stdin.write(chunk.numpy().tobytes())
                watchdog.touch()
            proc.stdin.close()
            stderr = proc.stderr.read()
            return_code = proc.wait()
        # KursatAs 2026-08-24: User interrupts and pipe failures must reap the
        # child process before control leaves the staging boundary.
        except BaseException as exc:
            failure = exc
        finally:
            if failure is not None or watchdog.timed_out:
                watchdog.abort()
            try:
                proc.stdin.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                if not stderr:
                    stderr = proc.stderr.read()
            except Exception:  # noqa: BLE001
                pass
            try:
                proc.stderr.close()
            except Exception:  # noqa: BLE001
                pass
            if proc.poll() is None:
                _kill_process(proc)
            watchdog.stop()

        if watchdog.timed_out:
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
            raise RuntimeError(
                "lossless shot staging stalled: no frame bytes moved for %.0f "
                "seconds; FFmpeg was stopped (%s)"
                % (watchdog.timeout, path)) from failure
        if failure is not None:
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
            detail = stderr.decode("utf-8", "replace")[-4000:].strip()
            if isinstance(failure, (BrokenPipeError, OSError)):
                raise RuntimeError(
                    "lossless shot staging pipe failed for %s%s"
                    % (path, (": " + detail) if detail else "")) from failure
            raise failure.with_traceback(failure.__traceback__)
        if return_code != 0:
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
            detail = stderr.decode("utf-8", "replace")[-4000:].strip()
            raise RuntimeError(
                "lossless temp write failed for %s (exit code %s)%s"
                % (path, return_code,
                   (": " + detail) if detail else ""))
        self.luma.append(imgs.mean(dim=(1, 2, 3)).float())
        self.std.append(imgs.std(dim=(1, 2, 3)).float())
        self.shots.append({"path": path, "frames": int(t), "w": w, "h": h})
        print("[Multishot-Advance] shot %d staged lossless (%d frames, %.1f MB) - "
              "host RAM holds statistics only."
              % (len(self.shots), t, os.path.getsize(path) / 2 ** 20),
              flush=True)

    def __del__(self):
        """Last-resort sweep for a run that never reached finalize()."""
        try:
            if getattr(self, "_finalized", True) or not getattr(self, "dir", ""):
                return
            import shutil
            n = len(getattr(self, "shots", ()))
            shutil.rmtree(self.dir, ignore_errors=True)
            try:
                os.rmdir(os.path.dirname(self.dir))
            except OSError:
                pass
            if n:
                print("[Multishot-Advance] run aborted before finalize - discarded "
                      "%d staged shot temp(s)." % n, flush=True)
        except Exception:  # noqa: BLE001
            # KursatAs 2026-08-23: Never raise during interpreter teardown.
            pass

    def _gains(self, mode, med=9):
        """The same math as _mn_normalize, computed from stored stats.

        Returns per-frame (luma_gain, contrast_gain) 1-D tensors, or None.
        """
        import torch
        import torch.nn.functional as F
        if mode == "off" or not self.shots:
            return None
        luma = torch.cat(self.luma)
        n = luma.shape[0]
        if n < 8:
            return None
        k = max(3, min(int(med) | 1, (n // 2) * 2 - 1))
        pad = k // 2

        def _med(v):
            x = F.pad(v[None, None], (pad, pad), mode="replicate")
            return x.unfold(-1, k, 1).median(dim=-1).values[0, 0]

        # KursatAs 2026-08-23: Mirror _mn_normalize targets and clamps exactly.
        med_l = _med(luma)
        # KursatAs 2026-08-23: Use raw median, matching the RAM path.
        target = luma.median()
        lg = (target / med_l.clamp_min(1e-4)).clamp(0.70, 1.43)
        cg = None
        if "contrast" in mode:
            sd = torch.cat(self.std)
            med_s = _med(sd)
            # KursatAs 2026-08-23: Anchor contrast to clean shot 1 statistics.
            s_target = sd[:self.shots[0]["frames"]].median()
            cg = (s_target / med_s.clamp_min(1e-4)).clamp(0.70, 1.43)
        return lg, cg, luma

    def _tag(self, master_path, prompt, extra_pnginfo):
        """Remux with prompt/workflow container tags via an FFMETADATA file."""
        import json
        tags = {}
        if prompt is not None:
            tags["prompt"] = json.dumps(prompt)
        for k, v in (extra_pnginfo or {}).items():
            tags[k] = json.dumps(v)
        if not tags:
            return

        def esc(s):
            for ch in ("\\", "=", ";", "#"):
                s = s.replace(ch, "\\" + ch)
            return s.replace("\n", "\\\n")

        meta = os.path.join(self.dir, "ffmeta.txt")
        with open(meta, "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\n")
            for k, v in tags.items():
                f.write("%s=%s\n" % (esc(k), esc(v)))
        tagged = master_path + ".tagged.mp4"
        r = subprocess.run(
            [_ffmpeg(), "-y", "-v", "error", "-i", master_path,
             "-f", "ffmetadata", "-i", meta, "-map_metadata", "1",
             "-map", "0", "-c", "copy",
             # KursatAs 2026-08-23: Preserve custom MP4 metadata keys.
             "-movflags", "use_metadata_tags", tagged])
        try:
            os.remove(meta)
        except OSError:
            pass
        if r.returncode != 0:
            raise RuntimeError("metadata remux exited %d" % r.returncode)
        os.replace(tagged, master_path)

    def finalize(self, master_path, mode, waveform, sr,
                 prompt=None, extra_pnginfo=None):
        """Re-stream temps through the gains into one encoder."""
        import torch
        # KursatAs 2026-08-23: Finalization failures retain staged recovery data.
        self._finalized = True
        if self.pending is not None:
            self._stage(self.pending)
            self.pending = None
        gains = self._gains(mode)
        if gains is not None:
            lg_all, cg_all, luma_all = gains
            print("[Multishot-Advance] normalize (%s): global target from %d "
                  "frames of stats." % (mode, sum(s["frames"] for s in self.shots)),
                  flush=True)
        w, h = self.shots[0]["w"], self.shots[0]["h"]

        wav_path = os.path.join(self.dir, "master_audio.wav")
        # KursatAs 2026-08-23: Use stdlib wave; portable installs may lack torchcodec.
        import wave
        wf = waveform if waveform.ndim == 2 else waveform[0]
        pcm = (wf.cpu().float().clamp(-1, 1).t() * 32767.0).round().to(
            torch.int16).numpy().tobytes()
        with wave.open(wav_path, "wb") as wv:
            wv.setnchannels(int(wf.shape[0]))
            wv.setsampwidth(2)
            wv.setframerate(int(sr))
            wv.writeframes(pcm)

        cmd = [_ffmpeg(), "-y", "-v", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "%dx%d" % (w, h), "-r", "%.6f" % self.fps, "-i", "-",
               "-i", wav_path,
               "-c:v", "libx264", "-crf", "10", "-preset", "veryfast",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "320k",
               "-shortest", master_path]
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        watchdog = _MasterAssemblyWatchdog()
        watchdog.start(enc)
        off = 0
        encoder_rc = None
        failure = None
        try:
            for s in self.shots:
                dec = subprocess.Popen(
                    [_ffmpeg(), "-v", "error", "-i", s["path"],
                     "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                    stdout=subprocess.PIPE)
                watchdog.track(enc, dec)
                try:
                    frame_bytes = s["w"] * s["h"] * 3
                    fi = 0
                    while True:
                        buf = dec.stdout.read(frame_bytes * 16)
                        if not buf:
                            break
                        watchdog.touch()
                        nfr = len(buf) // frame_bytes
                        x = torch.frombuffer(bytearray(buf), dtype=torch.uint8)
                        x = x.reshape(nfr, s["h"], s["w"], 3).float() / 255.0
                        if gains is not None:
                            s_ = slice(off + fi, off + fi + nfr)
                            g = lg_all[s_].view(-1, 1, 1, 1)
                            if cg_all is not None:
                                # KursatAs 2026-08-23: Apply contrast around the
                                # original mean and luma gain only to that mean.
                                c = cg_all[s_].view(-1, 1, 1, 1)
                                m = luma_all[s_].view(-1, 1, 1, 1)
                                x = (x - m) * c + m * g
                            else:
                                x = x * g
                        payload = ((x.clamp(0, 1) * 255).round()
                                   .to(torch.uint8).numpy().tobytes())
                        enc.stdin.write(payload)
                        watchdog.touch()
                        fi += nfr
                    decoder_rc = dec.wait()
                    if watchdog.timed_out:
                        raise RuntimeError("master assembly watchdog interrupted "
                                           "a stalled decoder")
                    if decoder_rc != 0:
                        raise RuntimeError(
                            "master decode failed on %s (exit code %s) - "
                            "shot temps kept in %s"
                            % (s["path"], decoder_rc, self.dir))
                    watchdog.touch()
                    off += s["frames"]
                finally:
                    try:
                        dec.stdout.close()
                    except Exception:  # noqa: BLE001
                        pass
                watchdog.track(enc)

            enc.stdin.close()
            encoder_rc = enc.wait()
        # KursatAs 2026-08-23: Cleanup must also cover user interrupts.
        except BaseException as exc:
            failure = exc
        finally:
            if failure is not None or watchdog.timed_out:
                watchdog.abort()
                try:
                    enc.stdin.close()
                except Exception:  # noqa: BLE001
                    pass
            watchdog.stop()

        if watchdog.timed_out:
            raise RuntimeError(
                "master assembly stalled: no video bytes moved for %.0f "
                "seconds; FFmpeg was stopped and shot temps were kept in %s"
                % (watchdog.timeout, self.dir)) from failure
        if failure is not None:
            if isinstance(failure, (BrokenPipeError, OSError)):
                raise RuntimeError(
                    "master assembly pipe failed - shot temps kept in %s"
                    % self.dir) from failure
            raise failure.with_traceback(failure.__traceback__)
        if encoder_rc != 0:
            raise RuntimeError("master encode failed - shot temps kept in %s"
                               % self.dir)
        # KursatAs 2026-08-23: Embed drag-drop metadata through FFMETADATA to
        # avoid Windows argv limits; metadata failure must not discard video.
        try:
            self._tag(master_path, prompt, extra_pnginfo)
        except Exception as _te:  # noqa: BLE001
            print("[Multishot-Advance] WARNING: could not embed workflow "
                  "metadata (%s) - the master itself is fine." % _te,
                  flush=True)
        for s in self.shots:
            try:
                os.remove(s["path"])
            except OSError:
                pass
        try:
            os.remove(wav_path)
        except OSError:
            pass
        # KursatAs 2026-08-23: Remove the shared parent only after it is empty.
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)
        stage_parent = os.path.dirname(self.dir)
        for empty_dir in (stage_parent, os.path.dirname(stage_parent)):
            try:
                os.rmdir(empty_dir)
            except OSError:
                pass
        print("[Multishot-Advance] master written: %s (%.1f MB)"
              % (master_path, os.path.getsize(master_path) / 2 ** 20),
              flush=True)
        return master_path
