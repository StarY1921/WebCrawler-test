import * as T from './three.module.js'

const V=(x,y,z)=>new T.Vector3(x,y,z), pi=Math.PI
const ink=0x22292f, dark=0x46515a, steel=0x84909a, snow=0xfafaf5, grey=0xc6ced1, yellow=0xffce00
const boxGeo=new T.BoxGeometry(), tubeGeo=new T.CylinderGeometry(1,1,1,16)
const paints=new Map()
function part(parent,geo,c,x,y,z){
  if(!paints.has(c)) paints.set(c,new T.MeshStandardMaterial({color:c,roughness:.62,metalness:.14,side:T.DoubleSide}))
  const mesh=new T.Mesh(geo,paints.get(c))
  mesh.position.set(x,y,z);mesh.castShadow=mesh.receiveShadow=true
  parent.add(mesh);return mesh
}
function group(parent,x=0,y=0,z=0){
  const g=new T.Group();g.position.set(x,y,z);parent.add(g);return g
}
function box(g,x,y,z,w,h,d,c){
  const b=part(g,boxGeo,c,x,y,z);b.scale.set(w,h,d);return b
}
function tube(g,x,y,z,r,h,c){
  const m=part(g,tubeGeo,c,x,y,z);m.scale.set(r,h,r);return m
}
function beam(g,a,b,r,c){
  const u=V(...a),v=V(...b),center=u.clone().lerp(v,.5)
  const m=tube(g,...center.toArray(),r,u.distanceTo(v),c)
  m.quaternion.setFromUnitVectors(V(0,1,0),v.sub(u).normalize());return m
}
function ring(g,x,y,z,r,d,c){
  const b=part(g,new T.TorusGeometry(r,d,6,72),c,x,y,z)
  b.rotation.x=pi/2;return b
}
// Batch structural parts by geometry and material. Joints remain separately animated.
function batch(g){
  const bins=new Map()
  for(const m of g.children) if(m.isMesh && !m.isInstancedMesh){
    const key=m.geometry.id+'-'+m.material.id
    if(!bins.has(key)) bins.set(key,[])
    bins.get(key).push(m)
  }
  for(const items of bins.values()) if(items.length>2){
    const m=new T.InstancedMesh(items[0].geometry,items[0].material,items.length)
    items.forEach((obj,i)=>{obj.updateMatrix();m.setMatrixAt(i,obj.matrix);g.remove(obj)})
    m.castShadow=m.receiveShadow=true;g.add(m)
  }
}
function mast(g,x,y,z,h){
  const a=group(g,x,y,z)
  for(let i=0;i<4;i++){
    let k=i*pi/2,point=(t,f)=>[Math.cos(t)*(.28-.23*f),h*f,Math.sin(t)*(.28-.23*f)]
    beam(a,point(k,0),point(k,1),.027,dark)
    for(let j=0;j<9;j++) beam(a,point(k,j/9),point(k+pi/2,(j+1)/9),.014,steel)
  }
  for(let i=0;i<5;i++) tube(a,0,h+i*.14,0,.037,.14,i%2?ink:yellow)
  box(a,0,h*.7,.19,.18,.5,.1,snow);batch(a)
}
function antenna(base){
  const yaw=group(base,0,2.7,0)
  const dish=group(yaw)
  dish.rotation.x=.82
  const radius=2.56, curve=r=>.124*r*r
  for(let i=0;i<5;i++){
    const r=radius*(i+1)/5
    ring(dish,0,curve(r)-.035,0,r,.027,i===4?ink:steel)
    const profile=[]
    for(let j=0;j<=4;j++){
      const t=(i+(j+.016)/4)*radius/5
      profile.push(new T.Vector2(t,curve(t)))
    }
    const geo=new T.LatheGeometry(profile,4,0,pi/12-.009)
    for(let j=0;j<24;j++){
      const panel=part(dish,geo,(j+i)%8===0?grey:(i%2?0xe5e9e9:snow),0,0,0)
      panel.rotation.y=j*pi/12
    }
  }
  for(let j=0;j<24;j++){
    let t=j*pi/12,p=r=>[r*Math.cos(t),curve(r)-.145,r*Math.sin(t)]
    beam(dish,[0,-.63,0],p(radius),.024,dark)
    beam(dish,p(1.35),p(radius),.02,steel)
    if(j%6===0) beam(dish,p(2.25),[0,2.25,0],.031,ink)
    if(j%3===0) beam(dish,p(2.53),p(2.64),.038,yellow)
  }
  tube(dish,0,.04,0,.28,.13,ink);tube(dish,0,2.18,0,.16,.51,dark)
  tube(dish,0,2.34,0,.19,.19,yellow);tube(dish,0,2.56,0,.04,.36,ink)
  for(const x of [-.74,.74]){
    beam(yaw,[x,-1.65,.4],[x,-.24,-.35],.16,grey)
    beam(yaw,[x,-1.65,-.95],[x,-.24,-.35],.12,ink)
    tube(yaw,x,-.27,-.35,.31,.38,yellow).rotation.z=pi/2
  }
  batch(dish);batch(yaw);return yaw
}
function factory(world){
  const units=[],heads=[]
  for(let i=0;i<5;i++){
    const x=(i-2)*2.22,g=group(world,x,0,0)
    units.push(g)
    for(const [y,w,c] of [[-.85,1.93,ink],[-.63,2.06,grey],[-.42,1.83,dark],[-.24,1.9,snow]])
      box(g,0,y,0,w,.21,w,c)
    for(const s of [-1,1]){
      box(g,s*.79,.59,-.6,.19,1.73,.23,dark)
      box(g,s*.79,1.24,-.6,.2,.24,.26,yellow)
      for(let j=0;j<7;j++)box(g,s*.75,-.58,-.54+.18*j,.08,.22,.08,ink)
    }
    const base=g.children.length
    if(i===0){
      for(let k=0;k<3;k++)ring(g,0,.2+k*.31,0,.63-k*.13,.046,dark)
      tube(g,0,.6,0,.11,1.5,yellow)
    }else if(i===1){
      for(let j=0;j<5;j++)box(g,0,.08+j*.21,0,1.24,.1,.96,j===3?yellow:grey).rotation.y=.08*j
    }else if(i===2){
      for(let j=-1;j<=1;j++)for(let k=-1;k<=1;k++){
        const h=.4+.4*(1+Math.cos(j*2+k))
        box(g,j*.45,h/2,k*.45,.36,h,.36,steel)
        box(g,j*.45,h,k*.45,.36,.09,.36,j===k?yellow:snow)
      }
    }else if(i===3){
      for(let j=0;j<3;j++)box(g,0,.12+j*.37,0,1.3-j*.22,.19,1.3-j*.22,j===1?yellow:dark).rotation.y=.78
    }else{
      for(let j=0;j<6;j++){
        box(g,0,.12+j*.24,0,1.35,.21,1.15,j===5?yellow:ink)
        box(g,-.38,.12+j*.24,.58,.42,.052,.02,yellow)
      }
    }
    const parts=g.children.slice(base)
    const head=group(g);heads.push(head)
    for(const part of parts)head.add(part)
    for(let j=0;j<8;j++)box(g,-.73+j*.21,-.41,.94,.13,.099,.02,j<=i?yellow:ink)
    for(const side of [-1,1]){
      box(g,.84*side,-1.12,0,.13,.42,1.4,steel)
      box(g,.84*side,-1.38,0,.29,.11,1.51,ink)
    }
    batch(head);batch(g)
  }
  for(const z of [-.55,.55])box(world,0,-.49,z,11.9,.13,.12,yellow)
  const packet=box(world,0,1.8,0,.32,.32,.32,yellow)
  const deck=box(world,0,-1.5,0,13,.1,4.5,grey)
  deck.material=new T.ShadowMaterial({opacity:.17})
  deck.castShadow=false
  return {units,packet,heads}
}
function orbital(world){
  const frame=group(world,0,1.2)
  frame.rotation.z=.39
  const wings=[]
  for(const s of [-1,1]){
    const arm=group(frame)
    wings.push(arm)
    box(arm,s*2.84,0,0,4.9,.19,.18,steel)
    for(let i=0;i<3;i++){
      const x=s*(1.69+i*1.17)
      box(arm,x,0,0,1.09,3.6,.09,dark)
      for(let j=-9;j<=9;j++)box(arm,x,j*.19,.062,1.09,.016,.02,grey)
      for(let j=-2;j<=2;j++)box(arm,x+.24*j,0,.07,.012,3.56,.02,steel)
      box(arm,x,0,.1,1.15,.14,.13,yellow)
    }
    batch(arm)
  }
  for(let i=-3;i<=3;i++){
    tube(frame,0,i*.74,0,i===0?1.15:.78,.7,i%2?snow:grey)
    tube(frame,0,i*.74+.31,0,.85,.105,i%2?ink:yellow)
  }
  for(let k=0;k<24;k++){
    const a=k*pi/12
    box(frame,Math.cos(a)*2.27,0,Math.sin(a)*2.27,.43,.47,.55,k%4?snow:yellow).rotation.y=-a
    if(k%3===0)beam(frame,[0,0,0],[2.29*Math.cos(a),0,2.29*Math.sin(a)],.095,dark)
  }
  for(let s of [-1,1])ring(frame,0,s*.25,0,2.27,.064,dark)
  const receiver=antenna(frame);receiver.scale.setScalar(.42)
  receiver.position.y=3.14
  tube(frame,0,2.74,0,.39,.68,dark)
  mast(frame,0,-3.9,0,1.36)
  batch(frame)
  return (t,split)=>{frame.position.y=1.2+.12*Math.sin(t*.84);receiver.rotation.y=t*.22;receiver.position.y=3.14+split*.82
    wings.forEach((arm,i)=>{arm.rotation.x=.29*Math.sin(t*.46);arm.position.x=(i?1:-1)*split*.8})}
}

export function build(node){
  const renderer=new T.WebGLRenderer({alpha:true,antialias:true,powerPreference:'high-performance'})
  node.append(renderer.domElement)
  const scene=new T.Scene(), camera=new T.OrthographicCamera(-10,10,6,-6,.1,110)
  scene.fog=new T.FogExp2(0xf0f2f0,.019)
  const sun=new T.DirectionalLight(0xfff7e9,2.7)
  sun.position.set(-6,12,7);sun.castShadow=true
  Object.assign(sun.shadow.camera,{left:-10,right:10,bottom:-10,top:10})
  sun.shadow.mapSize.set(1536,1536);sun.shadow.bias=-.0005;sun.shadow.normalBias=.02
  const ambient=new T.HemisphereLight(0xf9fcff,0x9daabb,1.85)
  scene.add(sun,ambient)
  const plant=group(scene),orbit=group(scene)
  const {units,packet,heads}=factory(plant)
  const orbitTick=orbital(orbit)
  let angle=0,zoom=1,target=0,tilt=0,drag=null,focus=-1,flow=-1,mode=0,entrance=0,prior=""
  const lines=new T.MeshBasicMaterial({color:ink,wireframe:true,transparent:true,opacity:.32})
  const section=new T.Plane(V(-1,0,0),0)
  const clip=[section]
  let split=0,lighting=''
  const update=()=>{
    renderer.setPixelRatio(Math.min(devicePixelRatio,mode===1?.8:1.55))
    renderer.setSize(innerWidth,innerHeight)
    renderer.shadowMap.enabled=mode!==1
  }
  update();addEventListener('resize',update)
  node.onpointerdown=e=>{node.setPointerCapture(e.pointerId);drag=[e.clientX,target]}
  node.onpointermove=e=>{
    if(drag)target=drag[1]+(e.clientX-drag[0])*.006
    else tilt=e.clientX/innerWidth-.5
  }
  node.onpointerup=e=>{
    if(!plant.visible||!drag||Math.abs(e.clientX-drag[0])>5)return
    const ray=new T.Raycaster()
    ray.setFromCamera(new T.Vector2(e.clientX/innerWidth*2-1,1-e.clientY/innerHeight*2),camera)
    let item=ray.intersectObjects(units,true)[0]?.object
    while(item&&!units.includes(item))item=item.parent
    if(item)document.querySelector('#steps').children[units.indexOf(item)].click()
  }
  node.onlostpointercapture=()=>drag=null
  node.onwheel=e=>zoom=T.MathUtils.clamp(zoom*Math.exp(-e.deltaY*.001),.72,1.6)
  return {
    reset(){zoom=1;target=0;focus=-1},
    mode(value){mode=value;update()},
    select(i){focus=i},
    step(i,error=false){flow=i;packet.material=paints.get(yellow)
      if(error)packet.material=new T.MeshBasicMaterial({color:0xff5721})
    },
    draw(time,dt,page,view){
      const work=page==='factory', still=mode===2
      renderer.domElement.hidden=page==='archive'
      if(page==='archive')return
      orbit.visible=!work
      plant.visible=work
      if(lighting!==view.light){
        lighting=view.light
        const night=lighting==='night',dusk=lighting==='dusk'
        ambient.intensity=night?.88:1.85
        ambient.color.set(night?0x88a7c9:0xf9fcff)
        sun.color.set(night?0xcbe2ff:dusk?0xffc381:0xfff7e9)
        sun.position.set(dusk?10:-6,dusk?5:12,7)
        sun.intensity=night?1.95:2.7
        scene.fog.color.set(night?0x172029:dusk?0xf5ddc4:0xf0f2f0)
        lines.color.set(night?snow:ink)
      }
      split=still?Number(view.split):T.MathUtils.damp(split,Number(view.split),7,dt)
      if(orbit.visible)orbitTick(time,split)
      section.constant=view.cutAt
      renderer.clippingPlanes=view.cut?clip:[]
      if(view.overview)target=.1
      angle=T.MathUtils.damp(angle,target+(still?0:tilt*.17),8,dt)
      if(prior!==page){entrance=1;prior=page}
      entrance=still?0:T.MathUtils.damp(entrance,0,5,dt)
      const aspect=innerWidth/innerHeight
      const half=(work?Math.max(5,10/aspect):Math.max(5.8,8.9/aspect))*(1+.16*entrance+.16*split+(view.overview?.35:0))/zoom
      const shift=half*aspect*(view.clean?0:work?.35:.34)
      Object.assign(camera,{left:-half*aspect-shift,right:half*aspect-shift,top:half,bottom:-half})
      camera.updateProjectionMatrix()
      const az=angle+entrance*.42+(work?.31:.52)
      camera.position.set(17*Math.sin(az),view.overview?33:work?10:6.7,17*Math.cos(az))
      camera.lookAt(0,work?.28:1.12,0)
      scene.fog.density=work?.01:.018
      units.forEach((u,i)=>{
        heads[i].position.y=T.MathUtils.damp(heads[i].position.y,(focus===i?.92:split*.69)+(flow===i?.24:0),10,dt)
        u.rotation.y=T.MathUtils.damp(u.rotation.y,focus===i?.52:0,8,dt)
      })
      packet.visible=flow>=0
      packet.position.x=T.MathUtils.damp(packet.position.x,(flow-2)*2.22,10,dt)
      packet.position.y=2.6+.13*Math.sin(time*3);packet.rotation.set(time,time,.5)
      scene.overrideMaterial=view.line||entrance>.57?lines:null
      renderer.render(scene,camera)
    }
  }
}
