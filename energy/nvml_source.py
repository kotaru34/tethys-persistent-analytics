"""Read-only NVML sampler; no privileged GPU settings are changed."""
import time
from .accounting import Sample

class NvidiaSource:
    def __init__(self, uuid):
        import pynvml as nv
        self.nv=nv
        nv.nvmlInit()
        try:
            self.handle=nv.nvmlDeviceGetHandleByUUID(uuid)
        except BaseException:
            nv.nvmlShutdown()
            raise
    def read(self):
        nv=self.nv; h=self.handle
        def read(fn):
            try: return fn(h)
            except nv.NVMLError: return None
        w=read(nv.nvmlDeviceGetPowerUsage)
        counter=read(nv.nvmlDeviceGetTotalEnergyConsumption)
        util=read(nv.nvmlDeviceGetUtilizationRates)
        return Sample(time.time(), None if w is None else w/1000, counter,
                      None if util is None else util.gpu)
    def close(self):
        self.nv.nvmlShutdown()
