import os, cv2, numpy as np, mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision
LEFT,RIGHT,CENTRE,UNCERTAIN="LEFT","RIGHT","CENTRE","UNCERTAIN"

class VisionModule:
    def __init__(self,model_path,left_thr=-0.045,right_thr=0.045,confidence_threshold=0.55,smoothing=0.65,invert=True,gaze_thr=0.2):
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Missing vision model: {model_path}")
        self.left_thr,self.right_thr=left_thr,right_thr
        self.invert=invert; self.gaze_thr=gaze_thr; self.conf_thr=confidence_threshold; self.smoothing=smoothing
        self._smooth_yaw=0.0; self._ts=0
        opts=vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=model_path),
            running_mode=vision.RunningMode.VIDEO,num_faces=1)
        self.landmarker=vision.FaceLandmarker.create_from_options(opts)

    def process_frame(self,frame_bgr):
        rgb=cv2.cvtColor(frame_bgr,cv2.COLOR_BGR2RGB)
        image=mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb)
        self._ts+=33
        res=self.landmarker.detect_for_video(image,self._ts)
        if not res.face_landmarks:
            return {"head_direction":UNCERTAIN,"gaze_direction":UNCERTAIN,"confidence":0.0,"face_detected":False,"yaw":0.0}
        lm=res.face_landmarks[0]
        nose=np.array([lm[1].x,lm[1].z])
        le=np.array([lm[33].x,lm[33].z]); re=np.array([lm[263].x,lm[263].z])
        yaw=float(np.clip((nose[0]-((le+re)/2)[0])*2,-1,1))
        self._smooth_yaw=self.smoothing*self._smooth_yaw+(1-self.smoothing)*yaw
        def gaze(idx,a,b):
            rel=(lm[idx].x-lm[a].x)/max(abs(lm[b].x-lm[a].x),1e-6)
            return float(np.clip((rel-0.5)*2,-1,1))
        gaze_val=0.5*gaze(468,33,133)+0.5*gaze(473,362,263)
        if self.invert: yaw_out=-self._smooth_yaw; gaze_val=-gaze_val
        else: yaw_out=self._smooth_yaw
        conf=min(1.0,0.55+0.45*abs(self._smooth_yaw))
        return {"head_direction":self._cls(yaw_out,self.left_thr,self.right_thr),
                "gaze_direction":self._cls(gaze_val,-self.gaze_thr,self.gaze_thr),
                "confidence":round(conf,2),"face_detected":True,
                "yaw":round(yaw_out,3),"gaze_value":round(gaze_val,3)}
    @staticmethod
    def _cls(v,l,r):
        return LEFT if v<l else RIGHT if v>r else CENTRE
    def close(self): self.landmarker.close()
