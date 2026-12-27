"""只排除无侧滑、全程前进且沿通道跨越整个有限扇区的后轴路线。不排除倒车调整。"""
import math

from formal import require


def forward_limit(R,W,shape):
    F,B = shape['front'],shape['rear']
    m,M = sorted((shape['left'],shape['right']))
    I,O = R-W/2,R+W/2
    require(0<m<=M and F>=B>=m and I>0 and W>2*M,'外廓或扇区范围')
    # 后轴内切圆。横向两个边缘及前后边缘均至少离后轴 m 米。
    lo,hi = I+m,O-m
    radius = math.hypot(F,M)
    require(lo>radius,'后轴离弧心过近')
    alpha = math.asin(radius/lo)+1.e-8
    span = math.pi/2-2*alpha
    require(span>0,'无法保证整个矩形都在同一扇区')
    # 径向向量在车身方向的投影 t 超出 [-F,B] 时，远、近对角半径平方差
    # 大于容许的 O²-I²。对 |t| 的下界函数是凹的，最小值在端点处。
    # 左端用 r=lo，右端 |t|=r 时也在最小 r 处取下界。
    edges = []
    for start,delta in ((F,B*B-F*F),(B,F*F-B*B)):
        for t in (start,lo):
            diff = 2*t*(F+B)+delta+2*math.sqrt(lo*lo-t*t)*(m+M)+m*m-M*M
            edges.append(diff-(O*O-I*I))
    if min(edges)<=1.e-7:
        return None
    # 因 -F<t<B，径向向量的横向分量 u 不会变号，内侧半宽 a 保持不变。
    # |u|<=a 将使圆心落在矩形内。最近侧边点纵坐标为 -t，故 |u|>=I+a。外前角给出
    # g'=2t <= -(g+C)/F，其中 g=r²-(I+a)² >=0，导数按前进弧长。
    C = F*F+(I+m+M)**2-O*O
    if C<=1.e-7:
        return None
    max_length = F*math.log1p((hi*hi-lo*lo)/C)
    # 取首次到达上端角之前最后一次经过下端角的连续段，无需极角单调。
    min_length = lo*span
    if max_length>=min_length-1.e-7:
        return None
    return dict(inner_m=I,outer_m=O,axle_radius_m=[lo,hi],angular_trim_rad=alpha,
                diagonal_excess_m2=edges,C_m2=C,required_m=min_length,upper_m=max_length)
