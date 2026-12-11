# Spectral Raster Enhancement

A QGIS Processing plugin for radiometric contrast enhancement on single-band and multi-band raster layers. Each band is processed independently and exported as a tiled, LZW-compressed GeoTIFF while preserving georeferencing and projection.

## Enhancement Methods

* **Linear Stretch (Percentile)**: Clips extreme tail values according to *Cut Percentage* and stretches the remaining range across the target dynamic range.
* **Equalization**: Redistributes pixel intensities using the cumulative distribution function (CDF) to flatten the histogram.
* **Gamma Correction**: Applies a non-linear power transformation (`gamma < 1` brightens mid-tones, `gamma > 1` darkens).
* **Standard Deviation Stretch**: Stretches pixel values within `mean ± k × std` (`Std Multiplier`) across the target dynamic range.
* **CLAHE**: Applies Contrast Limited Adaptive Histogram Equalization to enhance local contrast (`CLAHE Clip Limit`).

## Output Data Types

* **Byte (8-bit)**: `0–255` (`NoData = 0`)
* **UInt16 (16-bit)**: `0–65535` (`NoData = 0`)
* **Float32 (32-bit)**: `0.0–1.0` (`NoData = -9999.0`)
