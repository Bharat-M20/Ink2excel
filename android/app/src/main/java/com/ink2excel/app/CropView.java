package com.ink2excel.app;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.view.MotionEvent;
import android.view.View;

/** Keeps the selection in original bitmap coordinates across display changes. */
@android.annotation.SuppressLint("ViewConstructor")
final class CropView extends View {
    private static final int LEFT=1, TOP=2, RIGHT=4, BOTTOM=8, MOVE=16;
    private final Bitmap source;
    private final RectF display=new RectF(), selection=new RectF(), initial=new RectF();
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final float density;
    private float scale, downX, downY;
    private int drag;

    // Only created for a decoded bitmap. There is no XML-only state.
    CropView(Context context,Bitmap source) {
        super(context);
        this.source=source;
        density=getResources().getDisplayMetrics().density;
        setContentDescription("Scan area. Drag its corners or edges to resize, or the centre to move.");
        setBackgroundColor(0xff152925);
        setFocusable(true);
        setClickable(true);
        reset();
    }

    void reset() {
        selection.set(0,0,source.getWidth(),source.getHeight());
        invalidate();
    }

    Rect bounds() {
        return new Rect(Math.max(0,(int)selection.left),Math.max(0,(int)selection.top),
                Math.min(source.getWidth(),(int)Math.ceil(selection.right)),
                Math.min(source.getHeight(),(int)Math.ceil(selection.bottom)));
    }

    Bitmap result() {
        Rect b=bounds();
        return Bitmap.createBitmap(source,b.left,b.top,b.width(),b.height());
    }

    @Override protected void onSizeChanged(int w,int h,int oldW,int oldH) {
        float inset=Math.min(14*density,Math.min(w,h)*.1f);
        scale=Math.min((w-2*inset)/source.getWidth(),(h-2*inset)/source.getHeight());
        float dx=(w-source.getWidth()*scale)/2, dy=(h-source.getHeight()*scale)/2;
        display.set(dx,dy,w-dx,h-dy);
    }

    @Override protected void onDraw(Canvas canvas) {
        if (scale<=0) return;
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(0xffffffff);
        canvas.drawBitmap(source,null,display,paint);
        float l=display.left+selection.left*scale, r=display.left+selection.right*scale;
        float t=display.top+selection.top*scale, b=display.top+selection.bottom*scale;
        paint.setColor(0x99001412);
        canvas.drawRect(display.left,display.top,display.right,t,paint);
        canvas.drawRect(display.left,b,display.right,display.bottom,paint);
        canvas.drawRect(display.left,t,l,b,paint);
        canvas.drawRect(r,t,display.right,b,paint);
        paint.setStyle(Paint.Style.STROKE);
        paint.setColor(0xff006a58);
        paint.setStrokeWidth(3*density);
        canvas.drawRect(l,t,r,b,paint);
        paint.setColor(0xffffffff);
        paint.setStrokeWidth(density);
        canvas.drawRect(l,t,r,b,paint);
        paint.setStyle(Paint.Style.FILL);
        for (int i=0;i<4;i++) {
            float x=(i&1)==0 ? l : r;
            float y=i<2 ? t : b;
            paint.setColor(0xff006a58);
            canvas.drawCircle(x,y,9*density,paint);
            paint.setColor(0xffffffff);
            canvas.drawCircle(x,y,6*density,paint);
        }
    }

    private static float clamp(float value,float low,float high) {
        return Math.max(low,Math.min(value,high));
    }

    @Override public boolean performClick() {
        super.performClick();
        Rect box=bounds();
        setContentDescription(getContext().getString(R.string.crop_size,box.width(),box.height()));
        return true;
    }

    // Keyboard and switch users can move the crop with arrow keys. Shift
    // adjusts the lower right edge, Alt adjusts the upper left edge.
    @Override public boolean onKeyDown(int key,android.view.KeyEvent event) {
        int step=Math.max(1,Math.min(source.getWidth(),source.getHeight())/100);
        int dx=0,dy=0;
        switch (key) {
            case android.view.KeyEvent.KEYCODE_DPAD_LEFT: dx=-step; break;
            case android.view.KeyEvent.KEYCODE_DPAD_RIGHT: dx=step; break;
            case android.view.KeyEvent.KEYCODE_DPAD_UP: dy=-step; break;
            case android.view.KeyEvent.KEYCODE_DPAD_DOWN: dy=step; break;
            default: return super.onKeyDown(key,event);
        }
        if (event.isShiftPressed()) {
            selection.right=clamp(selection.right+dx,selection.left+Math.min(24,selection.width()),source.getWidth());
            selection.bottom=clamp(selection.bottom+dy,selection.top+Math.min(24,selection.height()),source.getHeight());
        } else if (event.isAltPressed()) {
            selection.left=clamp(selection.left+dx,0,Math.max(0,selection.right-24));
            selection.top=clamp(selection.top+dy,0,Math.max(0,selection.bottom-24));
        } else selection.offset(clamp(dx,-selection.left,source.getWidth()-selection.right),
                clamp(dy,-selection.top,source.getHeight()-selection.bottom));
        invalidate();
        performClick();
        return true;
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        if (scale<=0) return false;
        float x=(event.getX()-display.left)/scale, y=(event.getY()-display.top)/scale;
        float w=source.getWidth(), h=source.getHeight();
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                float radius=26*density/scale;
                if (x<selection.left-radius || x>selection.right+radius ||
                        y<selection.top-radius || y>selection.bottom+radius) return false;
                initial.set(selection);
                downX=x; downY=y; drag=0;
                float horizontal=Math.min(radius,selection.width()/3);
                float vertical=Math.min(radius,selection.height()/3);
                if (x<=selection.left+horizontal) drag|=LEFT;
                if (x>=selection.right-horizontal) drag|=RIGHT;
                if (y<=selection.top+vertical) drag|=TOP;
                if (y>=selection.bottom-vertical) drag|=BOTTOM;
                if (drag==0) drag=MOVE;
                return true;
            case MotionEvent.ACTION_MOVE:
            case MotionEvent.ACTION_UP:
                float dx=x-downX,dy=y-downY;
                float minW=Math.min(initial.width(),Math.max(24,36*density/scale));
                float minH=Math.min(initial.height(),Math.max(24,36*density/scale));
                if (drag==MOVE) {
                    selection.set(initial);
                    selection.offset(clamp(dx,-initial.left,w-initial.right),clamp(dy,-initial.top,h-initial.bottom));
                }
                if ((drag&LEFT)!=0) selection.left=clamp(initial.left+dx,0,initial.right-minW);
                if ((drag&RIGHT)!=0) selection.right=clamp(initial.right+dx,initial.left+minW,w);
                if ((drag&TOP)!=0) selection.top=clamp(initial.top+dy,0,initial.bottom-minH);
                if ((drag&BOTTOM)!=0) selection.bottom=clamp(initial.bottom+dy,initial.top+minH,h);
                if (event.getActionMasked()==MotionEvent.ACTION_UP) {
                    drag=0;
                    if (dx==0 && dy==0) performClick();
                }
                invalidate();
                return true;
            case MotionEvent.ACTION_CANCEL:
                drag=0;
                selection.set(initial);
                invalidate();
                return true;
            default: return true;
        }
    }
}
