import os
from qgis import processing
from qgis.core import QgsApplication, QgsProcessingProvider, QgsRasterLayer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .SpectralEnhancementAlgorithm import SpectralRasterEnhancementAlgorithm


class SpectralRasterEnhancementProvider(QgsProcessingProvider):
    def loadAlgorithms(self, *args):
        self.addAlgorithm(SpectralRasterEnhancementAlgorithm())

    def id(self):
        return 'spectral_raster_enhancement_provider'

    def name(self):
        return 'Spectral Raster Enhancement'

    def icon(self):
        icon_path = os.path.join(os.path.dirname(__file__), 'icon.png')
        return QIcon(icon_path) if os.path.exists(icon_path) else QIcon()


class SpectralRasterEnhancement:
    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.action = None

    def initProcessing(self):
        self.provider = SpectralRasterEnhancementProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        self.initProcessing()

        icon = self.provider.icon() if self.provider else QIcon()
        self.action = QAction(icon, "Spectral Raster Enhancement", self.iface.mainWindow())
        self.action.triggered.connect(self.run)

        self.iface.addPluginToRasterMenu("Spectral Raster Enhancement", self.action)
        self.iface.addRasterToolBarIcon(self.action)

    def unload(self):
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

        if self.action is not None:
            self.iface.removePluginRasterMenu("Spectral Raster Enhancement", self.action)
            self.iface.removeRasterToolBarIcon(self.action)
            self.action.deleteLater()
            self.action = None

    def run(self):
        active_layer = self.iface.activeLayer()
        initial_params = {}

        if isinstance(active_layer, QgsRasterLayer) and active_layer.isValid():
            initial_params['INPUT_RASTER'] = active_layer

        processing.execAlgorithmDialog(
            "spectral_raster_enhancement_provider:spectralrasterenhancement",
            initial_params,
        )
