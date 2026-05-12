import numpy as np
import sys
path='embeddings.npz'
try:
    f = np.load(path, allow_pickle=True)
except Exception as e:
    print('ERROR_LOADING', e)
    sys.exit(1)
print('keys:', f.files)
for k in f.files:
    try:
        arr = f[k]
        shape = getattr(arr, 'shape', None)
        dtype = getattr(arr, 'dtype', None)
        print(f"{k}: dtype={dtype}, shape={shape}")
        if hasattr(arr, 'size') and arr.size>0:
            print(' sample[0]:', arr.flatten()[0])
    except Exception as e:
        print('error reading key', k, e)
f.close()
