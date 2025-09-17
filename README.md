# AI Spritesheet Aligner

A simple GUI tool for slicing, aligning, previewing, and exporting spritesheets.  
Supports per-frame offset adjustment, auto-centering, pixel erasing, and custom export resolutions.

## Features

- Slice spritesheets into frames using rows and columns.
- Adjust frame offsets manually (arrow keys, drag with right mouse).
- Auto-center frames by alpha mask.
- Preview animation with adjustable FPS and looping.
- Erase pixels in a frame by dragging with the middle mouse button (scroll wheel).
- Reset a frame to its original state if you make a mistake.
- Export aligned spritesheet and optionally individual frames.
- Custom resolution for exported frames.

## Requirements

- Python 3.8+
- [Pillow](https://pypi.org/project/Pillow/)
- [PySide6](https://pypi.org/project/PySide6/)

Install dependencies:
```bash
pip install Pillow PySide6
```

## Usage

1. **Run the tool:**
   ```bash
   python main.py
   ```

2. **Open a spritesheet:**  
   Use `File > Open Spritesheet…` or press `Ctrl+O`.

3. **Slice the sheet:**  
   Set the number of rows and columns, then click `Slice`.

4. **Adjust frames:**  
   - Select frames with `Prev`/`Next` buttons or `A`/`D` keys.
   - Move frame offset with arrow keys or drag with right mouse button.
   - Auto-center with `Auto-Center (this)` or `Auto-Center (all)`.
   - Erase pixels by pressing and dragging the middle mouse button.
   - Reset a frame with `Reset Frame`.

5. **Preview animation:**  
   - Use `Play`/`Pause` button or press `Space`.
   - Adjust FPS and loop option.

6. **Export:**  
   - Click `Export…` or press `Ctrl+E`.
   - Optionally export individual frames and set custom resolution.

## Keyboard Shortcuts

- `Ctrl+O`: Open spritesheet
- `Ctrl+E`: Export
- Arrow keys: Move frame offset
- `A`/`D`: Previous/Next frame
- `Space`: Play/Pause preview
- `Shift`/`Ctrl` + Arrow: Move offset faster

## Mouse Controls

- **Right button drag:** Move frame offset
- **Middle button drag:** Erase pixels in current frame

## License

MIT License
