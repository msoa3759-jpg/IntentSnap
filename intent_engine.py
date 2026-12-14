from dataclasses import dataclass
from typing import Optional
PASS,WAIT,STOP="PASS","WAIT","STOP"
FORWARD,LEFT,RIGHT,STOP_CMD="FORWARD","LEFT","RIGHT","STOP"
UNKNOWN,EXPIRED,UNCERTAIN="UNKNOWN","EXPIRED","UNCERTAIN"
TURN="TURN"   # a turn step spoken without a direction ("step three"): the head decides left or right

@dataclass
class DecisionInput:
    head_direction:str=UNCERTAIN
    gaze_direction:str=UNCERTAIN
    voice_command:str=UNKNOWN
    voice_confidence:float=0.0
    voice_reliable:bool=False
    obstacle_cm:Optional[float]=None
    sensor_valid:bool=False
    robot_connected:bool=False
    emergency_stop:bool=False
    command_age_seconds:float=0.0
    command_expiry_seconds:float=6.0
    obstacle_stop_cm:float=20.0
    obstacle_wait_cm:float=35.0
    vision_confidence:float=0.0
    vision_confidence_threshold:float=0.55
    turn_angle:int=90

@dataclass
class Decision:
    state:str; movement:str; reason:str; angle:int=0

class IntentEngine:
    def decide(self,i:DecisionInput)->Decision:
        # Normalise case so "left"/"LEFT" always compare equal
        i.voice_command=str(i.voice_command).upper()
        i.head_direction=str(i.head_direction).upper()
        i.gaze_direction=str(i.gaze_direction).upper()
        if i.emergency_stop: return Decision(STOP,STOP_CMD,"Emergency stop active")
        if i.voice_command==STOP_CMD: return Decision(STOP,STOP_CMD,"Voice STOP command")
        if not i.robot_connected: return Decision(STOP,STOP_CMD,"Robot disconnected")
        # An obstacle in FRONT only matters for driving forward. Turns behave the same with or without one:
        # the robot itself looks toward the side it will turn to and decides there.
        if i.voice_command not in (LEFT,RIGHT,TURN):
            if not i.sensor_valid or i.obstacle_cm is None: return Decision(STOP,STOP_CMD,"Sensor data missing/invalid")
            if i.obstacle_cm<=i.obstacle_stop_cm: return Decision(STOP,STOP_CMD,"Obstacle too close")
            if i.obstacle_cm<=i.obstacle_wait_cm: return Decision(WAIT,STOP_CMD,"Obstacle caution zone")
        if i.command_age_seconds>i.command_expiry_seconds: return Decision(WAIT,STOP_CMD,"Command expired")
        if i.voice_command in (UNKNOWN,EXPIRED) or not i.voice_reliable: return Decision(WAIT,STOP_CMD,"No reliable voice command")
        if i.head_direction==UNCERTAIN or i.vision_confidence<i.vision_confidence_threshold: return Decision(WAIT,STOP_CMD,"Vision uncertain")
        opposite={"LEFT":"RIGHT","RIGHT":"LEFT"}
        if opposite.get(i.head_direction)==i.gaze_direction: return Decision(WAIT,STOP_CMD,"Head and eyes disagree")
        if i.voice_command==FORWARD:
            return Decision(PASS,FORWARD,"Forward agreed") if i.head_direction=="CENTRE" else Decision(WAIT,STOP_CMD,"Forward conflict")
        if i.voice_command==TURN:
            if i.head_direction in (LEFT,RIGHT): return Decision(PASS,i.head_direction,f"Turn {i.turn_angle} degrees, head says {i.head_direction}",i.turn_angle)
            return Decision(WAIT,STOP_CMD,"Look left or right to choose the turn direction")
        if i.voice_command in (LEFT,RIGHT):
            return Decision(PASS,i.voice_command,"Voice and vision agree",i.turn_angle) if i.head_direction==i.voice_command else Decision(WAIT,STOP_CMD,"Direction conflict")
        return Decision(WAIT,STOP_CMD,"Unhandled state")
