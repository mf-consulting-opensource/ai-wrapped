(function (T) {
  'use strict';
  const ink = 0x2b0d33, pink = 0xff9dc6, yellow = 0xffd02e, green = 0x12b886;
  const red = 0xff5a3c, violet = 0x7c5cff, white = 0xffffff;
  const colors = [green, yellow, pink, red, violet, white];
  const {sin, cos, min, max, abs, atan2, PI} = Math;
  const clamp = (x, a, b) => min(b, max(a, x));
  const vec = (x, y, z) => new T.Vector3(x, y, z);

  // A repeatable cast and heap, including after replay.
  function random() {
    let seed = 2612;
    return () => (seed = seed * 16807 % 2147483647) / 2147483647;
  }

  // Clip the corners of a unit box to give the edges a narrow highlight.
  function bevel() {
    const g = new T.BoxGeometry(1, 1, 1, 3, 3, 3);
    const p = g.attributes.position, v = vec(), core = vec();
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i);
      for (const k of ['x','y','z']) {
        if (abs(v[k]) < .4) v[k] = Math.sign(v[k]) * .43;
      }
      core.copy(v).clampScalar(-.43, .43);
      v.sub(core).setLength(.07).add(core);
      p.setXYZ(i, v.x, v.y, v.z);
    }
    g.computeVertexNormals();
    return g;
  }

  function stage(canvas, opts, build, orbit = true) {
    let renderer;
    try {
      renderer = new T.WebGLRenderer({canvas, alpha:true, antialias:true, preserveDrawingBuffer:true});
    } catch (_) { return null; }
    renderer.setClearColor(0, 0);
    renderer.physicallyCorrectLights = true;
    renderer.outputEncoding = T.sRGBEncoding;
    const scene = new T.Scene();
    const camera = orbit ? new T.OrthographicCamera(-1,1,1,-1,.1,500)
                         : new T.PerspectiveCamera(36,1,.1,500);
    const light = new T.DirectionalLight(0xffefd9, 1.85);
    light.position.set(-5,9,6);
    scene.add(light, new T.HemisphereLight(white, 0xc6a0de, 1.65));
    const still = opts.still === true;
    const paint = new T.MeshLambertMaterial();
    const color = new T.Color(), dummy = new T.Object3D();
    function batch(g, n, opacity = 1) {
      const mat = opacity === 1 ? paint : new T.MeshLambertMaterial({
        transparent:true, opacity, depthWrite:false
      });
      const mesh = new T.InstancedMesh(g, mat, n);
      mesh.frustumCulled = false;
      scene.add(mesh);
      return mesh;
    }
    function put(mesh, i, tint, x,y,z, w,h,d, yaw=0, roll=0, pitch=0) {
      dummy.position.set(x,y,z);
      dummy.rotation.set(pitch,yaw,roll,'YXZ');
      dummy.scale.set(w,h,d);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);
      if (tint != null) {
        color.setHex(tint);
        if (T.ColorManagement.legacyMode) color.convertSRGBToLinear();
        mesh.setColorAt(i, color);
      }
    }

    // Fit the projected silhouette, including the empty end of the calendar.
    const point = vec();
    function fit(points, aspect, yaw, elevation, margin) {
      camera.position.set(sin(yaw)*cos(elevation), sin(elevation), cos(yaw)*cos(elevation)).multiplyScalar(120);
      camera.lookAt(0,0,0);
      camera.updateMatrixWorld();
      let l=Infinity, r=-Infinity, b=Infinity, t=-Infinity;
      for (const p of points) {
        point.copy(p).applyMatrix4(camera.matrixWorldInverse);
        l=min(l,point.x); r=max(r,point.x); b=min(b,point.y); t=max(t,point.y);
      }
      const h=max((r-l)/aspect,t-b,1)*margin/2, w=h*aspect;
      camera.left=(l+r)/2-w; camera.right=(l+r)/2+w;
      camera.bottom=(b+t)/2-h; camera.top=(b+t)/2+h;
      camera.updateProjectionMatrix();
    }

    let width=0, height=0, time=0, angle=0, drag=null, frame=0, last=null, dead=false;
    const api = {start, stop, resize, dispose};
    const draw = build({batch, put, fit, camera, api, still,
      project(p) {
        const v=point.copy(p).project(camera);
        return {x:(1+v.x)*width/2, y:(1-v.y)*height/2};
      },
      reset() { time=0; last=null; render(); }
    });
    function render() {
      if (dead || !width || !height) return;
      draw(time,width/height,angle);
      renderer.render(scene,camera);
      opts.onFrame?.();
    }
    function resize() {
      if (dead) return;
      width=canvas.clientWidth; height=canvas.clientHeight;
      if (!width || !height) return;
      renderer.setPixelRatio(min(window.devicePixelRatio || 1,2));
      renderer.setSize(width,height,false);
      render();
    }
    function tick(now) {
      if (last !== null) time+=(now-last)/1000;
      last=now;
      frame=requestAnimationFrame(tick);
      render();
    }
    function start() {
      if (!dead && !still && !frame) frame=requestAnimationFrame(tick);
    }
    function stop() {
      cancelAnimationFrame(frame);
      frame=0; last=null;
    }
    function pointer(e) {
      if (e.pointerType !== 'mouse') return;
      if (e.type==='pointerdown' && e.button===0) {
        drag={x:e.clientX, angle};
        canvas.setPointerCapture(e.pointerId);
      } else if (e.type==='pointermove' && drag) {
        angle=clamp(drag.angle+(e.clientX-drag.x)*1.6/width,-.8,.8);
        if (!frame) render();
      } else if (e.type!=='pointermove') drag=null;
    }
    const events=orbit ? ['pointerdown','pointermove','pointerup','pointercancel','lostpointercapture'] : [];
    events.forEach(k=>canvas.addEventListener(k,pointer));
    function dispose() {
      if (dead) return;
      dead=true; stop();
      events.forEach(k=>canvas.removeEventListener(k,pointer));
      const resources=new Set([paint]);
      scene.traverse(m=>{
        if (!m.isMesh) return;
        resources.add(m.geometry); resources.add(m.material);
        m.dispose();
      });
      resources.forEach(r=>r.dispose());
      renderer.dispose();
    }
    resize();
    return api;
  }

  function skyline(canvas, opts={}) {
    return stage(canvas,opts,({batch,put,fit,api,project})=>{
      const day=86400000, start=Date.parse(opts.start || '2026-01-01');
      const end=Date.parse(opts.end || '2026-12-14');
      const offset=(new Date(start).getUTCDay()+6)%7;
      const weeks=Math.ceil(((end-start)/day+1+offset)/7);
      const data=new Map(opts.days), cells=new Map(), active=[], bounds=[];
      let peak={date:null,commits:0};
      for (let ms=start; ms<=end; ms+=day) {
        const date=new Date(ms).toISOString().slice(0,10), commits=data.get(date)||0;
        const i=(ms-start)/day+offset;
        cells.set(date,vec(Math.floor(i/7)-(weeks-1)/2,0,i%7-3));
        if (commits) active.push(commits);
        if (commits>peak.commits) peak={date,commits};
      }
      api.busiest=peak;
      api.project=date=>cells.has(date) ? project(cells.get(date)) : null;
      active.sort((a,b)=>a-b);
      const cuts=[.25,.5,.75].map(q=>active[Math.floor(q*active.length)]);
      const box=new T.BoxGeometry(), bars=batch(box,active.length);
      const tiles=batch(box,cells.size-active.length,.4);
      let a=0,b=0;
      for (const [date,p] of cells) {
        const n=data.get(date)||0;
        p.y=n ? weeks*.45*n/peak.commits : .045;
        const tint=date===peak.date ? violet : colors[cuts.filter(c=>n>c).length];
        put(n?bars:tiles,n?a++:b++,n?tint:white,p.x,p.y/2,p.z,.88,p.y,.88);
        bounds.push(p,vec(p.x,0,p.z));
      }
      return (t,aspect,angle)=>{
        const yaw=clamp(.97*aspect-1.67,-1.14,.42)+angle+.085*sin(t*.43);
        fit(bounds,aspect,yaw,.49+.15*max(0,1-aspect),1.11);
      };
    });
  }

  function pile(canvas, opts={}) {
    return stage(canvas,opts,({batch,put,fit,still,api,reset})=>{
      const n=Math.round((opts.count ?? 167748)/(opts.perCube || 100));
      const rand=random(), cubes=batch(new T.BoxGeometry(),n), spots=[], bounds=[];
      // A rising cone wavefront ensures that each support lands first.
      const radius=Math.ceil(Math.cbrt(n*1.35))+1;
      for (let x=-radius;x<=radius;x++) for (let z=-radius;z<=radius;z++) {
        const r=Math.hypot(x,z);
        for (let y=0;y+r*1.04<radius;y++) {
          spots.push({x:x+rand()*.16-.08,y:y+.5,z:z+rand()*.16-.08,
            order:y+r*1.04+rand()*.94,turn:rand()*.32-.16});
        }
      }
      spots.sort((a,b)=>a.order-b.order);
      spots.length=n;
      spots.forEach(({x,y,z,turn},i)=>{
        put(cubes,i,colors[Math.floor(rand()*6)],x,y,z,.94,.98,.94,turn);
        bounds.push(vec(x,y+.5,z),vec(x,y-.5,z));
      });
      cubes.instanceMatrix.setUsage(T.DynamicDrawUsage);
      api.replay=reset;
      let settled=0;
      return (t,aspect,angle)=>{
        fit(bounds,aspect,.57+angle+.12*sin(t*.45),.39,1.13);
        if (still) return;
        if (!t) settled=0;
        cubes.count=min(n,Math.ceil(t*n/2.82));
        for (let i=settled;i<cubes.count;i++) {
          const s=t-i*2.82/n, {x,y,z,turn}=spots[i];
          const fall=max(0,1-s/.46), bounce=clamp((s-.46)/.22,0,1);
          const dy=radius*2.5*fall*(2-fall)+1.4*bounce*(1-bounce);
          put(cubes,i,null,x,y+dy,z,.94,.98,.94,turn+fall*2,fall*.9,fall*.6);
          if (s>=.68) settled=i+1;
        }
        cubes.instanceMatrix.needsUpdate=true;
      };
    });
  }

  function robots(canvas, opts={}) {
    return stage(canvas,opts,({batch,put,camera})=>{
      const n=opts.n ?? 75, rand=random();
      const box=new T.BoxGeometry(), round=bevel(), ball=new T.SphereGeometry(.5,8,6);
      const shells=batch(round,n*2), parts=batch(box,n*8), bulbs=batch(ball,n);
      const feet=batch(new T.CylinderGeometry(.5,.5,.01,12),n+1,.18);
      const cast=Array.from({length:n},(_,i)=>({
        tint:colors[(i+Math.floor(rand()*5))%6], phase:rand()*PI*2,
        period:3+rand()*6, offset:rand()*8, turns:rand()<.42,
        dx:rand()*.28-.14, dz:rand()*.48-.24
      }));

      // The manager peeks over the board, eyes darting toward the crowd.
      const skin=0xe8a274, hair=0x5a2a1d;
      const suit=batch(round,50), details=batch(ball,12);
      let m=0, h=0;
      function piece(tint,x,y,z,w,height,d,roll=0,yaw=0) {
        put(suit,m++,tint,x,y,z,w,height,d,yaw,roll);
      }
      function oval(tint,x,y,z,w,height,d) {
        put(details,h++,tint,x,y,z,w,height,d);
      }
      for (const side of [-1,1]) {
        piece(ink,side*.34,.57,0,.49,1.08,.56,-side*.065);
        piece(hair,side*.38,.15,.13,.61,.29,.88);
      }
      piece(ink,0,1.56,0,1.56,1.47,.85);
      piece(white,0,2,.435,.61,.58,.08);
      piece(red,0,1.95,.49,.19,.56,.07);
      piece(red,0,2.18,.5,.22,.22,.08,PI/4);
      piece(skin,0,2.36,0,.65,.43,.57);
      piece(skin,0,3.18,0,1.72,1.49,1.22,-.045);
      piece(hair,0,3.92,-.05,1.89,.57,1.37,-.04);
      piece(hair,-.44,3.82,.59,1.18,.4,.32,.24);
      piece(hair,.56,3.89,.59,.79,.38,.28,-.22);
      piece(hair,.08,4.22,0,.46,.38,.48,.48);
      for (const side of [-1,1]) {
        oval(skin,.87*side,3.04,0,.41,.51,.44);
        piece(hair,.82*side,3.52,.04,.19,.63,1.07);
        oval(white,side*.365,3.22,.61,.53,.58,.21);
        oval(ink,side*.365-.09,3.26,.714,.19,.27,.09);
        piece(hair,side*.37,3.59,.66,.47,.087,.1,-side*.35);
        piece(ink,side*.102,2.79,.627,.24,.065,.07,-side*.35);
        piece(ink,side*.88,1.77,.24,.41,.96,.58,side*.29);
      }
      oval(skin,0,3.03,.68,.26,.23,.27);
      oval(white,.72,3.39,.63,.1,.24,.08);
      piece(hair,.21,1.52,.82,1.42,1.63,.13,-.14);
      piece(white,.21,1.52,.902,1.32,1.53,.045,-.14);
      piece(ink,.32,2.27,.95,.58,.21,.08,-.14);
      for (let j=0;j<3;j++) {
        piece(ink,.35-.05*j,1.94-.31*j,.94,.62,.045,.02,-.14);
        piece(green,-.14-.05*j,2.01-.31*j,.94,.14,.14,.025,-.14);
      }
      piece(ink,-.79,1.39,.59,.56,.4,.54,.1);
      piece(ink,.94,1.66,.57,.4,.42,.55);
      oval(skin,-.52,1.4,.84,.45,.5,.48);
      oval(skin,.91,1.72,.87,.44,.49,.45);
      suit.count=m; details.count=h;
      suit.scale.setScalar(1.22);
      details.scale.setScalar(1.22);
      put(feet,n,ink,0,0,0,3.05,1,1.62);

      // Solve distance in camera space. Near feet and far antennae both
      // constrain the frame, especially when the deck changes orientation.
      let elevation, distance, center, prevAspect;
      let painted=false;
      function arrange(aspect) {
        const cols=min(n || 1,max(1,Math.round(Math.sqrt(n*clamp(aspect*.87,.32,4.5)))));
        elevation=clamp(.65-.12*aspect,.34,.61);
        cast.forEach((bot,i)=>{
          const row=Math.floor(i/cols), num=min(cols,n-row*cols);
          bot.x=(i%cols-(num-1)/2)*1.64+bot.dx+(row%2 ? .27 : -.27);
          bot.z=-3.1-row*1.85+bot.dz;
          bot.yaw=atan2(-bot.x,-bot.z)*.77;
          put(feet,i,ink,bot.x,0,bot.z,1.38,1,.96);
        });
        feet.instanceMatrix.needsUpdate=true;
        const limits=[], c=cos(elevation), s=sin(elevation);
        function include(x,y,z) {
          limits.push([x,c*y-s*z,s*y+c*z]);
        }
        for (const bot of cast) {
          for (const z of [bot.z-.55,bot.z+.55]) {
            include(abs(bot.x)+.82,0,z); include(abs(bot.x)+.82,1.78,z);
          }
          include(abs(bot.x)+.28,2.48,bot.z);
        }
        include(1.6,0,1.35); include(1.6,5.45,1.35);
        const slope=Math.tan(camera.fov*PI/360)/1.08;
        let low=-Infinity,high=Infinity;
        distance=0;
        for (const [x,y,z] of limits) {
          distance=max(distance,z+x/(slope*aspect));
          low=max(low,y+z*slope); high=min(high,y-z*slope);
        }
        distance=max(distance,(low-high)/(2*slope));
        low-=distance*slope; high+=distance*slope;
        // Center the visible edges even when width sets the distance.

        for (let pass=0; pass<16; pass++) {
          const mid=(low+high)/2;
          let upper=-Infinity, lower=Infinity;
          for (const [,y,z] of limits) {
            const v=(y-mid)/(distance-z);
            upper=max(upper,v); lower=min(lower,v);
          }
          if (upper+lower>0) low=mid;
          else high=mid;
        }
        center=(low+high)/2;
        camera.aspect=aspect;
        camera.updateProjectionMatrix();
      }
      return (t,aspect)=>{
        if (aspect!==prevAspect) { arrange(aspect); prevAspect=aspect; }
        const drift=.031*sin(.42*t), c=cos(elevation), s=sin(elevation);
        const focus=vec(0,center*c,-center*s);
        camera.position.set(sin(drift)*c,s,cos(drift)*c).multiplyScalar(distance).add(focus);
        camera.lookAt(focus);
        let k=0;
        cast.forEach((bot,i)=>{
          const {x,z,yaw,tint,phase,turns}=bot;
          const hop=max(0,1-abs(((t+bot.offset)%bot.period)-.32)/.32);
          const lift=.38*hop*(2-hop), bob=.038*sin(t*3+phase);
          const head=yaw+(turns ? .34*sin(1.7*t+phase):0);
          const y=1.38+lift+bob, wiggle=.19*sin(4*t+phase);
          const face=tint===white ? violet : ink;
          put(shells,i,painted ? null : tint,x,.67+lift+bob,z,.81,.65,.57,yaw);
          put(shells,n+i,painted ? null : tint,x,y,z,1.24,.81,.83,head);
          function part(color,u,v,w,a,b,d,angle,roll=0) {
            put(parts,k++,painted ? null : color,x+u*cos(angle)+w*sin(angle),v,z-u*sin(angle)+w*cos(angle),a,b,d,angle,roll);
          }
          part(face,0,y,.404,1.04,.52,.085,head);
          for (const side of [-1,1]) {
            part(white,side*.235,y,.455,.28,.31,.046,head);
            part(ink,side*.235,y,.486,.126,.17,.03,head);
            part(ink,side*.22,.19+lift,0,.22,.38,.34,yaw);
          }
          part(ink,-.16*sin(wiggle),y+.54,0,.057,.36,.057,head,wiggle);
          const u=-.34*sin(wiggle);
          put(bulbs,i,painted ? null : (tint===yellow ? red : yellow),x+u*cos(head),y+.735,z-u*sin(head),.21,.21,.21);
        });
        for (const mesh of [shells,parts,bulbs]) {
          mesh.instanceMatrix.needsUpdate=true;
        }
        painted=true;
      };
    },false);
  }

  window.Scenes={robots,skyline,pile};
})(window.THREE);
