import os
import traceback
import numpy as np
from osgeo import gdal
from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterDestination,
    QgsProcessingParameterRasterLayer,
)
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QIcon

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False


class SpectralRasterEnhancementAlgorithm(QgsProcessingAlgorithm):
    INPUT_RASTER = 'INPUT_RASTER'
    METHOD = 'METHOD'
    CUT_PERCENT = 'CUT_PERCENT'
    GAMMA = 'GAMMA'
    STD_FACTOR = 'STD_FACTOR'
    CLIP_LIMIT = 'CLIP_LIMIT'
    OUTPUT_DTYPE = 'OUTPUT_DTYPE'
    OUTPUT_RASTER = 'OUTPUT_RASTER'

    def tr(self, string):
        return QCoreApplication.translate('SpectralRasterEnhancement', string)

    def createInstance(self):
        return SpectralRasterEnhancementAlgorithm()

    def name(self):
        return 'spectralrasterenhancement'

    def displayName(self):
        return self.tr('Spectral Histogram Enhancement')

    def group(self):
        return self.tr('Spectral Raster Enhancement')

    def groupId(self):
        return 'spectralrasterenhancement'

    def shortHelpString(self) -> str:
        return self.tr("""
<h2>Spectral Raster Enhancement Tools</h2>
<p>Applies radiometric contrast enhancements independently to each band of single-band or multi-band rasters, outputting a compressed, tiled GeoTIFF.</p>
<ul>
  <li><b>Linear Stretch (Percentile)</b>: Clips extreme percentiles (<i>Cut Percentage</i>) and stretches values across the full target dynamic range.</li>
  <li><b>Equalization</b>: Flattens the histogram via cumulative distribution mapping.</li>
  <li><b>Gamma Correction</b>: Non-linear brightness adjustment (<i>Gamma &lt; 1</i> brightens mid-tones, <i>Gamma &gt; 1</i> darkens).</li>
  <li><b>Standard Deviation Stretch</b>: Stretches values within <i>mean ± k × std</i> (<i>Std Multiplier</i>) across the target range.</li>
  <li><b>CLAHE</b>: Adaptive local histogram equalization with contrast limiting (<i>CLAHE Clip Limit</i>).</li>
</ul>
<h3>Output Data Types</h3>
<ul>
  <li><b>Byte (8-bit)</b>: 0–255 (NoData = 0)</li>
  <li><b>UInt16 (16-bit)</b>: 0–65535 (NoData = 0)</li>
  <li><b>Float32 (32-bit)</b>: 0.0–1.0 (NoData = -9999.0)</li>
</ul>
""")

    def icon(self):
        icon_path = os.path.join(os.path.dirname(__file__), 'icon.png')
        return QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

    def initAlgorithm(self, config=None):
        self.methods = [
            self.tr('Linear Stretch (Percentile)'),
            self.tr('Equalization'),
            self.tr('Gamma Correction'),
            self.tr('Standard Deviation Stretch'),
            self.tr('CLAHE'),
        ]
        self.output_dtypes = [
            self.tr('Byte (8-bit, 0–255)'),
            self.tr('UInt16 (16-bit, 0–65535)'),
            self.tr('Float32 (32-bit, 0.0–1.0)'),
        ]

        self.addParameter(
            QgsProcessingParameterRasterLayer(self.INPUT_RASTER, self.tr('Input Raster'))
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.METHOD, self.tr('Method'), self.methods, defaultValue=0
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.CUT_PERCENT,
                self.tr('Cut Percentage (%) [Linear Stretch]'),
                type=QgsProcessingParameterNumber.Double,
                minValue=0.0,
                maxValue=49.9,
                defaultValue=2.0,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.GAMMA,
                self.tr('Gamma Value [Gamma Correction]'),
                type=QgsProcessingParameterNumber.Double,
                minValue=0.1,
                maxValue=10.0,
                defaultValue=1.0,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.STD_FACTOR,
                self.tr('Std Multiplier (k) [Std Dev Stretch]'),
                type=QgsProcessingParameterNumber.Double,
                minValue=0.1,
                maxValue=10.0,
                defaultValue=2.0,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.CLIP_LIMIT,
                self.tr('CLAHE Clip Limit [CLAHE]'),
                type=QgsProcessingParameterNumber.Double,
                minValue=0.5,
                maxValue=20.0,
                defaultValue=2.0,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.OUTPUT_DTYPE,
                self.tr('Output Data Type'),
                self.output_dtypes,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterRasterDestination(self.OUTPUT_RASTER, self.tr('Enhanced Image'))
        )

    def _dtype_spec(self, dtype_index: int):
        if dtype_index == 0:
            return gdal.GDT_Byte, np.uint8, 255.0, 0
        if dtype_index == 1:
            return gdal.GDT_UInt16, np.uint16, 65535.0, 0
        if dtype_index == 2:
            return gdal.GDT_Float32, np.float32, 1.0, -9999.0
        raise QgsProcessingException(self.tr(f"Unsupported output data type index: {dtype_index}"))

    def _scale_to_target(self, norm_01: np.ndarray, np_dtype, scale_max: float) -> np.ndarray:
        scaled = np.clip(norm_01, 0.0, 1.0) * scale_max
        if np.issubdtype(np_dtype, np.floating):
            return scaled.astype(np_dtype)
        return np.rint(scaled).astype(np_dtype)

    def _equalize_norm01(self, valid_data: np.ndarray) -> np.ndarray:
        vmin, vmax = float(valid_data.min()), float(valid_data.max())
        if vmax <= vmin:
            return np.zeros_like(valid_data, dtype=np.float64)
        hist, bin_edges = np.histogram(valid_data, bins=256, range=(vmin, vmax))
        cdf = hist.cumsum().astype(np.float64)
        cdf_min = cdf[cdf > 0][0] if np.any(cdf > 0) else 0.0
        cdf_max = cdf[-1]
        if cdf_max <= cdf_min:
            return np.zeros_like(valid_data, dtype=np.float64)
        cdf_norm = (cdf - cdf_min) / (cdf_max - cdf_min)
        bin_centers = 0.5 * (bin_edges[:-1] + bin_edges[1:])
        return np.interp(valid_data, bin_centers, cdf_norm)

    def _enhance_band(
        self,
        valid_data: np.ndarray,
        method_index: int,
        cut_percent: float,
        gamma: float,
        std_factor: float,
        clip_limit: float,
        np_dtype,
        scale_max: float,
        feedback,
    ) -> np.ndarray:
        if method_index == 0:  # Linear Stretch (Percentile)
            p_min, p_max = np.percentile(valid_data, [cut_percent, 100.0 - cut_percent])
            span = p_max - p_min
            if span <= 0:
                return np.zeros_like(valid_data, dtype=np_dtype)
            norm_01 = (np.clip(valid_data, p_min, p_max) - p_min) / span
            return self._scale_to_target(norm_01, np_dtype, scale_max)

        if method_index == 1:  # Equalization
            norm_01 = self._equalize_norm01(valid_data)
            return self._scale_to_target(norm_01, np_dtype, scale_max)

        if method_index == 2:  # Gamma Correction
            vmin, vmax = float(valid_data.min()), float(valid_data.max())
            span = vmax - vmin
            if span <= 0:
                return np.zeros_like(valid_data, dtype=np_dtype)
            norm = np.clip((valid_data - vmin) / span, 0.0, 1.0)
            norm_01 = np.power(norm, 1.0 / gamma)
            return self._scale_to_target(norm_01, np_dtype, scale_max)

        if method_index == 3:  # Standard Deviation Stretch
            mean_val = float(np.mean(valid_data))
            std_val = float(np.std(valid_data))
            if std_val <= 0:
                return np.zeros_like(valid_data, dtype=np_dtype)
            low = mean_val - std_factor * std_val
            high = mean_val + std_factor * std_val
            span = high - low
            if span <= 0:
                return np.zeros_like(valid_data, dtype=np_dtype)
            norm_01 = (np.clip(valid_data, low, high) - low) / span
            return self._scale_to_target(norm_01, np_dtype, scale_max)

        if method_index == 4:  # CLAHE
            vmin, vmax = float(valid_data.min()), float(valid_data.max())
            span = vmax - vmin
            if span <= 0:
                return np.zeros_like(valid_data, dtype=np_dtype)
            if not HAS_CV2:
                feedback.pushWarning(
                    "OpenCV (cv2) is not available; falling back to global Equalization for CLAHE."
                )
                norm_01 = self._equalize_norm01(valid_data)
                return self._scale_to_target(norm_01, np_dtype, scale_max)
            base_8bit = np.rint((valid_data - vmin) / span * 255.0).astype(np.uint8)
            clahe = cv2.createCLAHE(clipLimit=float(clip_limit), tileGridSize=(8, 8))
            eq_8bit = clahe.apply(base_8bit.reshape(-1, 1)).ravel()
            norm_01 = eq_8bit.astype(np.float64) / 255.0
            return self._scale_to_target(norm_01, np_dtype, scale_max)

        raise QgsProcessingException(self.tr(f"Unsupported method index: {method_index}"))

    def processAlgorithm(self, parameters, context, feedback):
        raster_layer = self.parameterAsRasterLayer(parameters, self.INPUT_RASTER, context)
        if not raster_layer:
            raise QgsProcessingException(self.tr('Invalid input raster layer.'))

        method_index = self.parameterAsInt(parameters, self.METHOD, context)
        cut_percent = self.parameterAsDouble(parameters, self.CUT_PERCENT, context)
        gamma = self.parameterAsDouble(parameters, self.GAMMA, context)
        std_factor = self.parameterAsDouble(parameters, self.STD_FACTOR, context)
        clip_limit = self.parameterAsDouble(parameters, self.CLIP_LIMIT, context)
        dtype_index = self.parameterAsInt(parameters, self.OUTPUT_DTYPE, context)
        output_path = self.parameterAsOutputLayer(parameters, self.OUTPUT_RASTER, context)

        gdal_dtype, np_dtype, scale_max, nodata_val = self._dtype_spec(dtype_index)

        ds = None
        out_ds = None
        try:
            ds = gdal.Open(raster_layer.source(), gdal.GA_ReadOnly)
            if ds is None:
                raise QgsProcessingException(self.tr("Unable to open raster with GDAL."))

            band_count = ds.RasterCount
            if band_count == 0:
                raise QgsProcessingException(self.tr("Raster has no bands."))

            cols, rows = ds.RasterXSize, ds.RasterYSize
            driver = gdal.GetDriverByName('GTiff')
            out_ds = driver.Create(
                output_path,
                cols,
                rows,
                band_count,
                gdal_dtype,
                options=['COMPRESS=LZW', 'TILED=YES'],
            )
            if out_ds is None:
                raise QgsProcessingException(self.tr("Unable to create output GeoTIFF."))

            out_ds.SetGeoTransform(ds.GetGeoTransform())
            out_ds.SetProjection(ds.GetProjection())

            feedback.pushInfo(
                f"Processing {band_count} band(s) using '{self.methods[method_index]}' "
                f"({self.output_dtypes[dtype_index]})..."
            )

            for i in range(1, band_count + 1):
                if feedback.isCanceled():
                    feedback.pushInfo("Operation canceled by user.")
                    return {}

                feedback.setProgress((i - 1) / band_count * 100.0)
                feedback.pushInfo(f"Processing Band {i}/{band_count}...")

                band = ds.GetRasterBand(i)
                data = band.ReadAsArray()
                if data is None:
                    feedback.pushWarning(f"Band {i} could not be read. Skipping.")
                    continue

                data_f = data.astype(np.float64, copy=False)
                nodata = band.GetNoDataValue()

                mask = np.zeros(data_f.shape, dtype=bool)
                if nodata is not None:
                    mask |= (
                        np.isclose(data_f, nodata)
                        if np.issubdtype(data_f.dtype, np.floating)
                        else (data_f == nodata)
                    )
                mask |= ~np.isfinite(data_f)

                valid_data = data_f[~mask]
                output_data = np.full(data_f.shape, nodata_val, dtype=np_dtype)

                if valid_data.size == 0:
                    feedback.pushWarning(f"Band {i} contains only NoData/invalid pixels.")
                else:
                    output_data[~mask] = self._enhance_band(
                        valid_data,
                        method_index,
                        cut_percent,
                        gamma,
                        std_factor,
                        clip_limit,
                        np_dtype,
                        scale_max,
                        feedback,
                    )

                out_band = out_ds.GetRasterBand(i)
                out_band.WriteArray(output_data)
                out_band.SetNoDataValue(float(nodata_val))
                out_band.FlushCache()

            feedback.setProgress(100.0)
            feedback.pushInfo("✅ Complete.")

        except QgsProcessingException:
            raise
        except Exception as e:
            feedback.reportError(f"Error: {str(e)}")
            feedback.pushInfo(traceback.format_exc())
            return {}
        finally:
            out_ds = None
            ds = None

        return {self.OUTPUT_RASTER: output_path}
