import os
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
import imageio_ffmpeg

APP_TITLE = "AI Video Mark Helper"

class App:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("650x560")
        self.root.minsize(600, 520)
        self.files = []
        self.log_window = None
        self.log_text = None
        ttk.Label(root, text=APP_TITLE, font=("Segoe UI", 18, "bold")).pack(pady=(18, 4))
        ttk.Label(root, text="Batch-process a fixed corner area in videos you own or are authorized to edit.",
                  wraplength=590).pack(pady=(0, 14))

        top = ttk.Frame(root)
        top.pack(fill="x", padx=22)
        ttk.Button(top, text="Add videos…", command=self.add_files).pack(side="left")
        ttk.Button(top, text="Clear list", command=self.clear_files).pack(side="left", padx=8)
        self.count_label = ttk.Label(top, text="0 videos selected")
        self.count_label.pack(side="right")

        self.listbox = tk.Listbox(root, height=8, selectmode=tk.EXTENDED)
        self.listbox.pack(fill="both", expand=False, padx=22, pady=10)

        settings = ttk.LabelFrame(root, text="Fixed region — default: lower-left")
        settings.pack(fill="x", padx=22, pady=6)
        self.vars = {}
        defaults = [("Left (%)", 2.5), ("Top (%)", 95.0), ("Width (%)", 23.0), ("Height (%)", 4.5)]
        for i, (label, value) in enumerate(defaults):
            ttk.Label(settings, text=label).grid(row=i//2, column=(i%2)*2, sticky="w", padx=(12, 4), pady=7)
            var = tk.DoubleVar(value=value)
            self.vars[label] = var
            ttk.Entry(settings, textvariable=var, width=8).grid(row=i//2, column=(i%2)*2+1, sticky="w", padx=(0, 16), pady=7)

        method_frame = ttk.LabelFrame(root, text="Processing method")
        method_frame.pack(fill="x", padx=22, pady=6)
        self.method = tk.StringVar(value="Smart fill")
        for value in ("Smart fill", "Blur", "Black cover", "White cover", "Crop & Zoom"):
            ttk.Radiobutton(method_frame, text=value, variable=self.method, value=value).pack(anchor="w", padx=12, pady=2)

        bottom = ttk.Frame(root)
        bottom.pack(fill="x", padx=22, pady=(12, 6))
        self.output_label = ttk.Label(bottom, text="Output: a folder named Processed beside the source videos")
        self.output_label.pack(anchor="w")
        self.progress = ttk.Progressbar(root, mode="determinate")
        self.progress.pack(fill="x", padx=22, pady=6)
        self.status = ttk.Label(root, text="Ready", wraplength=590)
        self.status.pack(fill="x", padx=22, pady=4)
        self.run_btn = ttk.Button(root, text="Process selected videos", command=self.start)
        self.run_btn.pack(pady=12)

        ttk.Label(root, text="Please review the result. Smart fill may leave artifacts on complex or moving backgrounds.",
                  wraplength=590, foreground="#555").pack(pady=(0, 12))
    def open_log_window(self):
        if self.log_window and self.log_window.winfo_exists():
            self.log_window.lift()
            return

        self.log_window = tk.Toplevel(self.root)
        self.log_window.title("Video Processing Logs")
        self.log_window.geometry("750x480")

        title = ttk.Label(
            self.log_window,
            text="AI Video Processing — Live Logs",
            font=("Segoe UI", 13, "bold")
        )
        title.pack(anchor="w", padx=12, pady=10)

        self.log_text = tk.Text(
            self.log_window,
            bg="#111111",
            fg="#00FF66",
            insertbackground="white",
            font=("Consolas", 10),
            wrap="word"
        )
        self.log_text.pack(fill="both", expand=True, padx=12, pady=8)

        self.log_text.insert("end", "[INFO] Processing window ready.\n")
        self.log_text.config(state="disabled")

    def write_log(self, message):
        def update():
            if self.log_text and self.log_window and self.log_window.winfo_exists():
                self.log_text.config(state="normal")
                self.log_text.insert("end", message + "\n")
                self.log_text.see("end")
                self.log_text.config(state="disabled")

        self.root.after(0, update)
    def add_files(self):
        paths = filedialog.askopenfilenames(title="Choose videos", filetypes=[("Video files", "*.mp4 *.mov *.m4v"), ("All files", "*.*")])
        for p in paths:
            if p not in self.files:
                self.files.append(p)
                self.listbox.insert("end", p)
        self.count_label.config(text=f"{len(self.files)} videos selected")

    def clear_files(self):
        self.files.clear()
        self.listbox.delete(0, "end")
        self.count_label.config(text="0 videos selected")

    def start(self):
        if not self.files:
            messagebox.showinfo("No videos", "Please add at least one video.")
            return
        try:
            vals = {k: float(v.get()) for k, v in self.vars.items()}
            if not (0 <= vals["Left (%)"] < 100 and 0 < vals["Top (%)"] <= 100 and
                    0 < vals["Width (%)"] <= 100 and 0 < vals["Height (%)"] <= 30):
                raise ValueError()
        except Exception:
            messagebox.showerror("Invalid region", "Please enter valid percentages.")
            return
        self.run_btn.config(state="disabled")
        self.open_log_window()
        self.write_log("[INFO] Starting video processing...")
        self.progress["maximum"] = len(self.files)
        self.progress["value"] = 0

        method = self.method.get()
        threading.Thread(target=self.process_all, args=(vals, method), daemon=True).start()
  
    def process_all(self, vals, method):
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        failures = []

        for index, src in enumerate(self.files, start=1):
            try:
                src_path = Path(src)

                if not src_path.is_file():
                    raise RuntimeError(f"Video file not found: {src}")

                # Read video dimensions using imageio_ffmpeg
                reader = imageio_ffmpeg.read_frames(
                    str(src_path),
                    pix_fmt="rgb24"
                )

                try:
                    metadata = next(reader)
                finally:
                    reader.close()

                size = metadata.get("size") if isinstance(metadata, dict) else None

                if not size or len(size) != 2:
                    raise RuntimeError(
                        f"Could not read video dimensions. Metadata: {metadata}"
                    )

                width, height = map(int, size)

                if width <= 0 or height <= 0:
                    raise RuntimeError(
                        f"Invalid video dimensions: {width}x{height}"
                    )

                x = max(0, min(width - 2, round(width * vals["Left (%)"] / 100)))
                y = max(0, min(height - 2, round(height * vals["Top (%)"] / 100)))
                w = max(2, min(width - x, round(width * vals["Width (%)"] / 100)))
                h = max(2, min(height - y, round(height * vals["Height (%)"] / 100)))


                if method == "Smart fill":
                    vf = f"delogo=x={x}:y={y}:w={w}:h={h}:show=0"
                    args = ["-vf", vf]
                    maps = []

                elif method == "Blur":
                    graph = (
                        f"[0:v]split[base][tmp];"
                        f"[tmp]crop={w}:{h}:{x}:{y},boxblur=12:2[blur];"
                        f"[base][blur]overlay={x}:{y}[v]"
                    )
                    args = ["-filter_complex", graph]
                    maps = ["-map", "[v]", "-map", "0:a?"]

                elif method == "Crop & Zoom":
                    crop_bottom = 6
                    crop_h = int(height * (100 - crop_bottom) / 100)
                    crop_h = crop_h - crop_h % 2
                    target_w = width - width % 2
                    target_h = height - height % 2

                    vf = (
                        f"crop=iw:{crop_h}:0:0,"
                        f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                        f"crop={target_w}:{target_h}"
                    )
                    args = ["-vf", vf]
                    maps = []

                else:
                    color = "black" if method == "Black cover" else "white"
                    args = [
                        "-vf",
                        f"drawbox=x={x}:y={y}:w={w}:h={h}:color={color}:t=fill"
                    ]
                    maps = []

                out_dir = src_path.parent / "Processed"
                out_dir.mkdir(exist_ok=True)

                out = out_dir / (src_path.stem + "_processed.mp4")

                cmd = [
    ffmpeg, "-y", "-loglevel", "info",
    "-progress", "pipe:1", "-nostats",
    "-i", str(src_path)
] + args + maps + [
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", str(out)
                ]

                output_lines = []

                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )

                progress_data = {}

                for raw_line in process.stdout:
                    line = raw_line.strip()

                    if not line:
                        continue

                    output_lines.append(line)

                    if "=" in line:
                        key, value = line.split("=", 1)

                        if key in ("frame", "fps", "out_time", "speed"):
                            progress_data[key] = value

                        if key == "progress":
                            summary = (
                                f"Frame: {progress_data.get('frame', 'N/A')} | "
                                f"FPS: {progress_data.get('fps', 'N/A')} | "
                                f"Time: {progress_data.get('out_time', 'N/A')} | "
                                f"Speed: {progress_data.get('speed', 'N/A')}"
                            )
                            self.write_log("[PROGRESS] " + summary)
                            progress_data = {}

                    else:
                        self.write_log("[FFMPEG] " + line)

                return_code = process.wait()

                if return_code != 0:
                    error_text = "\n".join(output_lines) or "Unknown FFmpeg error."
                    log_path = out_dir / "ffmpeg_debug.txt"
                    log_path.write_text(error_text, encoding="utf-8")

                    self.write_log("[ERROR] Video processing failed.")

                    raise RuntimeError(
                        f"Video processing failed. Details saved to: {log_path}"
                    )

                self.write_log(
                    f"[SUCCESS] Finished processing: {src_path.name}"
                )

            except Exception as exc:
                failures.append(f"{Path(src).name}: {exc}")

            self.root.after(
                0, self.update_progress, index, len(self.files), Path(src).name
            )

        self.root.after(0, self.finish, failures)

    def update_progress(self, current, total, name):
        self.progress["value"] = current
        self.status.config(text=f"Processed {current}/{total}: {name}")

    def finish(self, failures):
        self.run_btn.config(state="normal")
        if failures:
            messagebox.showwarning("Finished with errors", "Some files could not be processed:\n\n" + "\n".join(failures[:8]))
            self.status.config(text="Finished with some errors. Check the messages.")
        else:
            messagebox.showinfo("Finished", "All videos processed. Results are in the Processed folders beside the original videos.")
            self.status.config(text="All done.")

if __name__ == "__main__":
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except Exception:
        pass
    App(root)
    root.mainloop()
