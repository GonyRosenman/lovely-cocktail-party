// Native vector drawing only. Geometry, effect and focus are selected by Love.
// A ribbon is a status indicator. The center meter is measured PCM, never generated.
static int renderWidth,renderHeight;
static double frameTime;
static BOOL reduceMotion;
static NSRect railRect;
static double displayTime(void){return renderWidth?frameTime:now();}
static void paintButton(NSRect r,int theme,NSString *title,NSString *glyph,BOOL hover,BOOL down){
    int fg[]={0xbfc0d7,0xf4f3ff,0x171427,0xffffff,0x32141e,0xd2caff,0xffb6bd};
    int bg[]={0x111222,0x22233a,0xe4deff,0x3a365c,0xff99a5,0x302b51,0x311f2d};
    int border[]={0,0x393b59,0,0x554e80,0,0x514975,0x573041};
    int radius=r.size.height>40?16:10;
    box(r,radius,bg[theme],border[theme]);
    if(hover||down){
        [[NSColor colorWithWhite:down?0:1 alpha:down?.14:.09] setFill];
        [[NSBezierPath bezierPathWithRoundedRect:r xRadius:radius yRadius:radius]fill];
    }
    int sz=r.size.height>40?16:13;
    if(!title.length){symbol(glyph,NSMakeRect(NSMidX(r)-8,NSMidY(r)-8,16,16),fg[theme]);return;}
    if(glyph.length){
        CGFloat tw=[title sizeWithAttributes:@{NSFontAttributeName:[NSFont boldSystemFontOfSize:sz]}].width;
        CGFloat margin=MAX(4,(r.size.width-tw-sz-7)/2.);
        symbol(glyph,NSMakeRect(NSMaxX(r)-margin-sz,NSMidY(r)-sz/2.,sz,sz),theme==3?0xc5bdff:fg[theme]);
        r.size.width-=sz+6;
    }
    label(title,r,sz,fg[theme],5);
}
static void glow(CGContextRef c,CGFloat x,CGFloat y,CGFloat w,CGFloat h,int ink,CGFloat a){
    CGContextSaveGState(c);
    CGContextTranslateCTM(c,x,y);CGContextScaleCTM(c,w,h);
    CGColorSpaceRef space=CGColorSpaceCreateDeviceRGB();
    CGFloat r=(ink>>16)/255.,g=((ink>>8)&255)/255.,b=(ink&255)/255.;
    CGFloat colors[]={r,g,b,a,r,g,b,a*.45,r,g,b,0};
    CGGradientRef grad=CGGradientCreateWithColorComponents(space,colors,NULL,3);
    CGContextDrawRadialGradient(c,grad,CGPointZero,0,CGPointZero,1,0);
    CGGradientRelease(grad);CGColorSpaceRelease(space);CGContextRestoreGState(c);
}
// The glow has no time component. Cache a single small sRGB texture, keyed
// by lane colors and idle state. Animating the folds never regenerates it.
static void background(CGContextRef c,NSRect r,int mode,int left,int right){
    static CGImageRef gradient;
    static int lastLeft,lastRight,dim;
    if(!gradient||lastLeft!=left||lastRight!=right||dim!=(mode==1)){
        if(gradient){CGImageRelease(gradient);gradient=NULL;}
        lastLeft=left;lastRight=right;dim=mode==1;
        CGColorSpaceRef rgb=CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        CGContextRef b=CGBitmapContextCreate(NULL,384,80,8,0,rgb,kCGImageAlphaPremultipliedLast);
        CGColorSpaceRelease(rgb);if(!b)return;
        CGContextSetRGBFillColor(b,17./255,17./255,38./255,1);
        CGContextFillRect(b,CGRectMake(0,0,384,80));
        CGContextSetBlendMode(b,kCGBlendModeScreen);
        glow(b,107.52,40,145.92,40,left,dim?.08:.25);
        glow(b,280.32,40,142.08,40,right,dim?.06:.31);
        glow(b,184.32,40,115.2,38.4,0x5245ff,dim?.06:.25);
        gradient=CGBitmapContextCreateImage(b);CGContextRelease(b);
    }
    if(gradient)CGContextDrawImage(c,r,gradient);
}
static void paintSignal(NSRect r,int mode,int left,int right){
    CGContextRef c=NSGraphicsContext.currentContext.CGContext;
    CGContextSaveGState(c);CGContextClipToRect(c,r);
    CGFloat x=r.origin.x,y=NSMidY(r),w=r.size.width,h=r.size.height;
    [color(0x111126) setFill];NSRectFill(r);
    double t=displayTime();
    int off=reduceMotion?32:MIN(32,MAX(0,(t-levelTime)*128));
    float amp=0;
    if(mode)for(int i=134;i<160;i++)amp+=levels[i+off]/26.f;
    double phase=(mode&&!reduceMotion)?t*1.32:0;
    double breadth=mode==0?.86:(mode==1?.17:mode==2?.48:.75)+(reduceMotion?0:.46*amp);
    CGFloat yscale=h*MIN(1.,breadth);
    background(c,r,mode,left,right);
    CGContextSetBlendMode(c,kCGBlendModePlusLighter);
    // Two caustic folds are anchored at the edges; no lane implies separation.
    for(int side=0;side<2;side++){
        CGContextSaveGState(c);
        if(side){CGContextTranslateCTM(c,x*2+w,y*2);CGContextScaleCTM(c,-1,-1);}
        double drift=.07*sin(phase+side*.9),breathe=.09*cos(phase*.7+side);
        NSColor *base=color(side?right:left);
        for(int n=0;n<=28;n++){
            CGFloat f=n/28.,a=f*f;
            NSColor *tint=[base blendedColorWithFraction:.56*(1-f) ofColor:color(side?0x7030ff:0x1465ff)];
            CGFloat opacity=(.073+.45*pow(f,6))*(mode==1?.45:1.);
            [[tint colorWithAlphaComponent:opacity] setStroke];
            CGContextSetLineWidth(c,.7+(1-f)*3.4);
            CGContextBeginPath(c);
            CGContextMoveToPoint(c,x-2,y+yscale*(.06-.09*f));
            CGContextAddCurveToPoint(c,x+w*.16,y+yscale*(.13-.04*f),x+w*(.16+drift),y-yscale*(.58-.28*a+breathe),x+w*(.32+drift),y-yscale*(.28-.38*f+breathe));
            CGContextAddCurveToPoint(c,x+w*(.43+drift),y+yscale*(.01+.38*a),x+w*(.48+.09*f),y+yscale*(.53-.67*f-breathe),x+w*(.635+.05*f),y+yscale*(.17-.38*f));
            CGContextAddCurveToPoint(c,x+w*(.78-drift),y-yscale*(.13+.27*a),x+w*.82,y+yscale*(.04+.16*f),x+w+3,y);
            CGContextStrokePath(c);
        }
        CGContextRestoreGState(c);
    }
    if(mode){
        for(int j=0;j<120;j++){
            CGFloat u=(j+.5)/120.,a=levels[40+j+off];
            CGFloat b=MAX(1.6,a*h*.57);
            CGContextSetRGBFillColor(c,.91,.95,1,.18+.7*a);
            CGContextFillRect(c,CGRectMake(round(x+w*(.21+u*.58))-1,y-b/2,2,b));
        }
    }
    CGContextRestoreGState(c);
}
