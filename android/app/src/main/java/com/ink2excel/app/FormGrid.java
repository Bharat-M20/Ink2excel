package com.ink2excel.app;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;

/** Follow long, slightly curved rules in both directions, independently of printed text. */
final class FormGrid {
    final List<Rule> horizontal, vertical;
    private final int width, height;

    private FormGrid(int w, int h, List<Rule> rows, List<Rule> columns) {
        width=w;
        height=h;
        horizontal=rows;
        vertical=columns;
    }

    private static final class Peak {
        final int along;
        final float across;
        int hits=1;
        Peak previous;
        Peak(int a, float b) { along=a; across=b; }
    }

    static final class Rule {
        final float[] pos;
        final int start, end;
        Rule(int length, int value) {
            pos=new float[length];
            Arrays.fill(pos,value);
            start=0;
            end=length-1;
        }
        Rule(int length, Peak last) {
            pos=new float[length];
            end=last.along;
            Peak second=last.previous;
            float slope=(last.across-second.across)/(end-second.along);
            for (int a=end;a<length;a++) pos[a]=last.across+(a-end)*slope;
            while (last.previous!=null) {
                Peak first=last.previous;
                slope=(last.across-first.across)/(last.along-first.along);
                for (int a=first.along;a<last.along;a++) pos[a]=first.across+(a-first.along)*slope;
                last=first;
            }
            start=last.along;
            for (int a=0;a<start;a++) pos[a]=last.across+(a-start)*slope;
        }
        float at(int i) { return pos[Math.max(0,Math.min(pos.length-1,i))]; }
        float center() { return at(pos.length/2); }
    }

    // Vote for short near-horizontal segments in a strip. Transpose the strides to
    // find vertical rules. Slopes can vary along a line and from one row to the next.
    private static List<Peak> peaks(boolean[] ink, int start, int end, int size,
                                     int alongStride, int acrossStride) {
        int[] best=new int[size], votes=new int[size];
        int mid=(start+end)/2;
        int step=Math.max(1,(end-start)/28);
        int samples=(end-start+step-1)/step;
        for (int tilt=-5;tilt<=5;tilt++) {
            Arrays.fill(votes,0);
            for (int a=start;a<end;a+=step) {
                int delta=Math.round((a-mid)*tilt*.04f);
                int low=Math.max(0,delta), high=Math.min(size,size+delta);
                int index=a*alongStride+low*acrossStride;
                for (int b=low;b<high;b++,index+=acrossStride)
                    if (ink[index]) votes[b-delta]++;
            }
            for (int b=0;b<size;b++) best[b]=Math.max(best[b],votes[b]);
        }
        List<Peak> peaks=new ArrayList<>();
        for (int b=0;b<size;) {
            if (best[b]<samples*.48f) { b++; continue; }
            int first=b, highest=0, mass=0, moment=0;
            while (b<size && best[b]>=samples*.48f) {
                highest=Math.max(highest,best[b]);
                mass+=best[b];
                moment+=best[b]*b++;
            }
            if (highest>=samples*.66f && b-first<=Math.max(8,size/90))
                peaks.add(new Peak(mid,(float)moment/mass));
        }
        return peaks;
    }

    private static List<Rule> trace(boolean[] ink, int w, int h, boolean horizontal) {
        int length=horizontal?w:h, size=horizontal?h:w;
        int strips=Math.max(12,Math.min(39,length/36));
        List<List<Peak>> slices=new ArrayList<>();
        List<Peak> candidates=new ArrayList<>();
        for (int s=0;s<strips;s++) {
            List<Peak> current=peaks(ink,s*length/strips,(s+1)*length/strips,
                    size,horizontal?1:w,horizontal?w:1);
            for (Peak p:current) {
                // Bridge one interrupted strip, e.g. handwriting crossing a rule.
                float nearest=Float.MAX_VALUE;
                for (int k=s-1;k>=Math.max(0,s-2);k--) {
                    for (Peak q:slices.get(k)) {
                        int distance=p.along-q.along;
                        float offset=p.across-q.across;
                        if (Math.abs(offset)>distance*.24f+1) continue;
                        float error=Math.abs(offset);
                        if (q.previous!=null) {
                            float slope=(q.across-q.previous.across)/(q.along-q.previous.along);
                            error=Math.abs(offset-distance*slope);
                            if (error>distance*.1f+2) continue;
                        }
                        if (q.hits+1>p.hits || q.hits+1==p.hits && error<nearest) {
                            p.hits=q.hits+1;
                            p.previous=q;
                            nearest=error;
                        }
                    }
                }
                if (p.hits>=Math.max(5,strips*(horizontal?.47f:.36f))) candidates.add(p);
            }
            slices.add(current);
        }
        candidates.sort((a,b)->Integer.compare(b.hits,a.hits));
        List<Rule> rules=new ArrayList<>();
        for (Peak candidate:candidates) {
            boolean duplicate=false;
            for (Rule rule:rules) {
                if (Math.abs(candidate.across-rule.at(candidate.along))<Math.max(6,size/120)) {
                    duplicate=true;
                    break;
                }
            }
            if (!duplicate) rules.add(new Rule(length,candidate));
        }
        rules.sort(Comparator.comparingDouble(Rule::center));
        return rules;
    }

    static FormGrid find(int w, int h, boolean[] ink) {
        if (Math.min(w,h)<160) return null;
        List<Rule> rows=trace(ink,w,h,true);
        if (rows.size()<4) return null;
        List<Rule> cols=trace(ink,w,h,false);
        if (cols.size()<2) return null;
        int[] first=cols.stream().mapToInt(c->c.start).sorted().toArray();
        int[] last=cols.stream().mapToInt(c->c.end).sorted().toArray();
        int top=first[(first.length-1)/2], bottom=last[last.length/2];
        // Exclude underlined headings and footer logos outside the ruled area.
        rows.removeIf(r -> r.center()<top-h*.065f || r.center()>bottom+h*.065f);
        if (rows.size()<4) return null;
        // A camera crop can remove either outer border but leave all internal
        // dividers. Infer it only when most row rules reach the image edge.
        long left=rows.stream().filter(r->r.start<w*.055f).count();
        long right=rows.stream().filter(r->r.end>w*.945f).count();
        if (left>rows.size()*.6f && cols.get(0).center()>w*.045f)
            cols.add(0,new Rule(h,0));
        if (right>rows.size()*.6f && cols.get(cols.size()-1).center()<w*.955f)
            cols.add(new Rule(h,w-1));
        if (cols.size()<3 || (cols.size()-1)*(rows.size()-1)>Sheet.MAX_CELLS) return null;
        return new FormGrid(w,h,rows,cols);
    }

    // A heading can span two subcolumns. Check for an actual divider here,
    // rather than extending a line that starts below the first row through it.
    boolean headerDivider(int col, boolean[] ink) {
        Rule rule=vertical.get(col);
        int x=Math.round(rule.at(Math.round(horizontal.get(0).center())));
        int start=Math.max(0,Math.round(horizontal.get(0).at(x)));
        int end=Math.min(height,Math.round(horizontal.get(1).at(x)));
        int inset=Math.max(2,(end-start)/8), hits=0;
        for (int y=start+inset;y<end-inset;y++) {
            int mid=Math.round(rule.at(y));
            for (int k=Math.max(0,mid-3);k<=Math.min(width-1,mid+3);k++) {
                if (ink[y*width+k]) { hits++; break; }
            }
        }
        return hits>=(end-start-2*inset)*.55f;
    }

    static final class Region {
        final int width, height;
        final int[] pixels;
        boolean blue;
        Region(int w,int h) {
            width=w;
            height=h;
            pixels=new int[w*h];
        }

        // Remove tiny flecks, parts of underlines and tails from the previous row.
        // Retain punctuation within a line, including decimal points.
        boolean clean(int lineHeight) {
            int w=width, h=height;
            int[] queue=new int[w*h];
            boolean[] visited=new boolean[w*h];
            int strong=0;
            for (int i=0;i<pixels.length;i++) {
                if (visited[i] || pixels[i]<26) continue;
                int end=1, left=w, right=0, top=h, bottom=0, dark=0;
                queue[0]=i;
                visited[i]=true;
                for (int k=0;k<end;k++) {
                    int p=queue[k], y=p/w, x=p%w;
                    left=Math.min(x,left); right=Math.max(x,right);
                    top=Math.min(y,top); bottom=Math.max(y,bottom);
                    if (pixels[p]>=80) dark++;
                    for (int ny=Math.max(y-1,0);ny<=Math.min(y+1,h-1);ny++)
                        for (int nx=Math.max(x-1,0);nx<=Math.min(x+1,w-1);nx++) {
                            int next=ny*w+nx;
                            if (!visited[next] && pixels[next]>=26) {
                                queue[end++]=next;
                                visited[next]=true;
                            }
                        }
                }
                int bw=right-left+1, bh=bottom-top+1;
                boolean fragment=bottom<lineHeight*.2f || (blue && (bottom<lineHeight*.45f
                        || (top<lineHeight*.10f && bottom<lineHeight*.64f) || top>=lineHeight));
                boolean rule=(top>lineHeight*.82f && (left<6 || right>=w-6) && bh<lineHeight*.18f)
                        || (bh<lineHeight*.16f && bw>4*bh && bottom>=lineHeight*.88f)
                        || (bw<4 && bh>bw*4 && (left<5 || right>=w-5));
                if (fragment || rule || dark<3 || end<Math.max(4,lineHeight/6)) {
                    for (int k=0;k<end;k++) pixels[queue[k]]=0;
                } else if (bh>=Math.max(3,lineHeight/9)) strong+=dark;
            }
            if (strong<Math.max(8,Math.min(24,lineHeight/3))) return false;
            for (int i=0;i<pixels.length;i++)
                pixels[i]=(pixels[i]<26 ? 255 : 255-pixels[i])*0x010101;
            return true;
        }
    }

    private int sample(byte[] data,float x,float y) {
        int ix=(int)x, iy=(int)y, i=iy*width+ix;
        int j=ix+1<width ? i+1 : i, dy=iy+1<height ? width : 0;
        float fx=x-ix, fy=y-iy;
        return Math.round(((data[i]&255)*(1-fx)+(data[j]&255)*fx)*(1-fy)
                + ((data[i+dy]&255)*(1-fx)+(data[j+dy]&255)*fx)*fy);
    }

    /** Unbend a cell between the four local rule traces. Keep original bounds for review. */
    Region crop(int row, int col, int endCol, byte[] contrast, byte[] pen, Sheet.Cell cell) {
        Rule top=horizontal.get(row), bottom=horizontal.get(row+1);
        Rule left=vertical.get(col), right=vertical.get(endCol);
        int cy=Math.round((top.center()+bottom.center())*.5f);
        int cx=Math.round((left.at(cy)+right.at(cy))*.5f);
        int w=Math.round(right.at(cy)-left.at(cy));
        int h=Math.round(bottom.at(cx)-top.at(cx));
        if (w<6 || h<6 || w>width || h>height) return null;
        // Blue ink often crosses a red baseline. Only allow the extra margin
        // if the colour of the writing is distinct from the ruling.
        int pad=Math.max(2,Math.min(6,Math.round(Math.min(width,height)*.0035f)));
        int extra=Math.round(h*.38f);
        Region region=new Region(w,h+extra);
        int[] colored=new int[region.pixels.length];
        int xMin=width, yMin=height, xMax=-1, yMax=-1;
        int marks=0, blue=0, blueRule=0;
        for (int y=0;y<h+extra;y++) {
            float v=(y+.5f)/h;
            for (int x=0;x<w;x++) {
                float u=(x+.5f)/w;
                int midX=Math.round(left.at(cy)*(1-u)+right.at(cy)*u);
                int midY=Math.round(top.at(midX)*(1-v)+bottom.at(midX)*v);
                float sx=left.at(midY)*(1-u)+right.at(midY)*u;
                int ix=Math.round(sx);
                float sy=top.at(ix)*(1-v)+bottom.at(ix)*v;
                if (sx<0 || sx>=width || sy<0 || sy>=height) continue;
                xMin=Math.min(xMin,(int)sx); xMax=Math.max(xMax,(int)sx);
                yMin=Math.min(yMin,(int)sy); yMax=Math.max(yMax,(int)sy);
                int p=y*w+x;
                colored[p]=sample(pen,sx,sy);
                if (y==h-1 && colored[p]>80) blueRule++;
                if (x>=pad && y>=pad && x<w-pad && y<h-pad) {
                    int mark=sample(contrast,sx,sy);
                    region.pixels[p]=mark;
                    if (mark>=80 && y>h*.28f) {
                        marks++;
                        if (colored[p]>=65) blue++;
                    }
                }
            }
        }
        if (xMax>=xMin && yMax>=yMin) {
            cell.x=xMin; cell.y=yMin; cell.width=xMax-xMin+1; cell.height=yMax-yMin+1;
        }
        if (blue>=8 && blue>marks*.55f && blueRule<w*.50f) {
            region.blue=true;
            System.arraycopy(colored,0,region.pixels,0,colored.length);
        }
        return region.clean(h) ? region : null;
    }
}
