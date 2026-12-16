"""Generate a Dark-Mode DORFic-styled assets/AppIcon.icns for the macOS app bundle."""

from __future__ import annotations

import os
import subprocess
import tempfile

from AppKit import (
    NSBezierPath,
    NSBitmapImageRep,
    NSColor,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSGradient,
    NSImage,
    NSMakePoint,
    NSMakeRect,
    NSMakeSize,
    NSPNGFileType,
    NSString,
)


def _draw_icon(size: int) -> bytes:
    image = NSImage.alloc().initWithSize_(NSMakeSize(size, size))
    image.lockFocus()

    pad = size * 0.08
    box = size - 2 * pad
    radius = size * 0.22
    rect = NSMakeRect(pad, pad, box, box)

    # Dark-mode carbon-obsidian DORFic rounded-square base
    bg_path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, radius, radius)
    grad = NSGradient.alloc().initWithStartingColor_endingColor_(
        NSColor.colorWithCalibratedRed_green_blue_alpha_(0.05, 0.06, 0.09, 1.0),
        NSColor.colorWithCalibratedRed_green_blue_alpha_(0.10, 0.13, 0.18, 1.0),
    )
    grad.drawInBezierPath_angle_(bg_path, 90.0)

    # Crisp kinetic orange rim
    border_color = NSColor.colorWithCalibratedRed_green_blue_alpha_(1.00, 0.35, 0.00, 0.90)
    border_color.setStroke()
    bg_path.setLineWidth_(max(1.5, size * 0.025))
    bg_path.stroke()

    # Top accent stripe inside the badge (orange -> signal red)
    stripe_h = size * 0.07
    stripe_rect = NSMakeRect(
        pad + size * 0.14, size - pad - stripe_h - size * 0.06, box - size * 0.28, stripe_h
    )
    stripe_path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        stripe_rect, stripe_h * 0.5, stripe_h * 0.5
    )
    stripe_grad = NSGradient.alloc().initWithStartingColor_endingColor_(
        NSColor.colorWithCalibratedRed_green_blue_alpha_(1.00, 0.35, 0.00, 1.0),
        NSColor.colorWithCalibratedRed_green_blue_alpha_(0.94, 0.14, 0.24, 1.0),
    )
    stripe_grad.drawInBezierPath_angle_(stripe_path, 0.0)

    # Rising probability telemetry bars in DORFic orange, red-orange, and signal red
    bar_specs = [
        (0.24, 0.28, (1.00, 0.45, 0.12, 0.95)),
        (0.43, 0.44, (1.00, 0.35, 0.00, 1.00)),
        (0.62, 0.62, (0.94, 0.14, 0.24, 1.00)),
    ]
    bar_w = size * 0.12
    bar_bottom = size * 0.21
    for x_frac, h_frac, rgba in bar_specs:
        bar_rect = NSMakeRect(size * x_frac, bar_bottom, bar_w, size * h_frac * 0.68)
        bar_path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            bar_rect, size * 0.03, size * 0.03
        )
        NSColor.colorWithCalibratedRed_green_blue_alpha_(*rgba).setFill()
        bar_path.fill()

    # "+EV" telemetry text in crisp daylight white
    if size >= 64:
        font = NSFont.boldSystemFontOfSize_(size * 0.145)
        attrs = {
            NSFontAttributeName: font,
            NSForegroundColorAttributeName: NSColor.colorWithCalibratedRed_green_blue_alpha_(
                0.96, 0.97, 0.99, 0.98
            ),
        }
        NSString.stringWithString_("+EV").drawAtPoint_withAttributes_(
            NSMakePoint(size * 0.21, size * 0.60), attrs
        )

    image.unlockFocus()

    tiff_data = image.TIFFRepresentation()
    rep = NSBitmapImageRep.imageRepWithData_(tiff_data)
    png_data = rep.representationUsingType_properties_(NSPNGFileType, None)
    return bytes(png_data)


def main() -> None:
    os.makedirs("assets", exist_ok=True)
    sizes = [16, 32, 64, 128, 256, 512]
    with tempfile.TemporaryDirectory() as tmpdir:
        iconset_dir = os.path.join(tmpdir, "AppIcon.iconset")
        os.makedirs(iconset_dir, exist_ok=True)
        for s in sizes:
            with open(os.path.join(iconset_dir, f"icon_{s}x{s}.png"), "wb") as f:
                f.write(_draw_icon(s))
            with open(os.path.join(iconset_dir, f"icon_{s}x{s}@2x.png"), "wb") as f:
                f.write(_draw_icon(s * 2))
        subprocess.run(
            ["iconutil", "-c", "icns", iconset_dir, "-o", "assets/AppIcon.icns"],
            check=True,
        )
    print("Generated Dark-Mode DORFic assets/AppIcon.icns")


if __name__ == "__main__":
    main()
