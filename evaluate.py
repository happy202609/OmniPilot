import os
os.environ["OMNI_OFFLINE"] = "1"
import json, cProfile
from main import BASE, run


def evaluate():
    for q,k,a,b in [("黑屏","black",2,4),("静音","silence",3,5),("同时","overlap",3,4)]:
        rows = list(run(BASE/"demo.mp4",q))
        print(json.dumps(rows))
        x,y = rows[-1]["results"][k][0]
        assert abs(x-a)<.06 and abs(y-b)<.06


if __name__=="__main__":
    cProfile.run("evaluate()", "profile.stats")
