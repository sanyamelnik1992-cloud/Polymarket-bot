import pickle, time
from concurrent.futures import ProcessPoolExecutor
import slack as K, glob
def go(a): return K.job(a, lo=.42, PR=(.12, .20, .30, .40, .50, .60))
if __name__ == "__main__":
    t = time.time(); A = [(f"games/{w}.json", sorted(glob.glob(f"games/{w}/orders/*.pkl"))[k::2]) for w in K.WS for k in (0, 1)]
    with ProcessPoolExecutor(3) as ex: Z = [x for z in ex.map(go, A) for x in z]
    line = {.12: .40, .20: .48, .30: .48, .40: .58, .50: .68, .60: .78}
    Z = [z for z in Z if z[8] >= line[z[0]] - 1e-9]; pickle.dump(Z, open("rungs_all.pkl", "wb")); print(len(Z), round(time.time() - t), "s")
