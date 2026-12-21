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
function observatory(world){
  const g=group(world)
  // Segmented rock shelf, service corridors and inspection balcony.
  for(let i=0;i<9;i++){
    tube(g,0,-2.85+i*.28,0,3.45-i*.085,.27,i%3===0?grey:snow)
  }
  for(let i=0;i<8;i++){
    const y=-.51+i*.225
    tube(g,0,y,0,[2.72,2.8,2.54,2.5,2.52,2.8,2.91,2.85][i],.22,[dark,ink,grey,ink,ink,steel,snow,ink][i])
  }
  for(let j=0;j<48;j++){
    let t=j*pi/24
    const post=(r,y,w,h,c)=>{
      box(g,Math.sin(t)*r,y,Math.cos(t)*r,w,h,.07,c).rotation.y=t
    }
    post(2.52,.24,.045,.8,grey);post(2.84,1.36,.026,.44,steel)
    if(j%4===0)post(2.81,.65,.27,.13,yellow)
    post(1.07,1.42,.066,.6,dark)
  }
  for(const h of [1.31,1.55]) ring(g,0,h,0,2.84,.018,h>1.4?yellow:dark)
  tube(g,0,1.18,0,1.34,.23,grey);tube(g,0,1.39,0,1.02,.23,ink);tube(g,0,1.56,0,1,.13,yellow)
  for(const x of [-3.6,3.55]){
    box(g,x,-1.23,-.6,1.8,3.1,2.7,grey)
    box(g,x,.34,-.6,1.97,.21,2.82,snow)
    for(let j=0;j<12;j++)box(g,x-.84+j*.15,-.86,.79,.074,1.67,.13,j%5?dark:ink)
    box(g,x,-.23,.91,1.85,.14,.13,yellow)
    mast(g,x,.47,-1.18,x<0?2.7:4.8)
    for(let j=0;j<3;j++)box(g,x+.24*j,.58,-.05,.17,.37,.67,steel)
  }
  mast(g,4.75,-1,-.5,4.2)
  // A rail viaduct enters from the distant valley.
  for(const [y,w,c] of [[-.65,.38,grey],[-.47,.18,dark],[-.335,.065,steel]])
    box(g,-6.9,y,2.45,15,w,1.05,c)
  for(let j=0;j<55;j++)box(g,-.22*j,-.28,2.45,.1,.08,1.05,grey)
  for(const z of [2.12,2.78])box(g,-6,-.21,z,12,.07,.065,ink)
  for(let j=0;j<11;j++){
    let x=-j*1.45
    box(g,x,-3.01,2.45,.36,4.51,.65,grey)
    beam(g,[x,-1.68,2.45],[x-.7,-.72,2.45],.13,steel)
    beam(g,[x,-1.68,2.45],[x+.7,-.72,2.45],.13,steel)
  }
  const train=group(g,-5,.01,2.43)
  for(let i=0;i<3;i++){
    box(train,i*1.28,0,0,1.22,.37,.59,snow)
    box(train,i*1.28,.01,.30,1.21,.15,.024,ink)
    box(train,i*1.28,-.10,.30,1.22,.055,.032,yellow)
    for(let k=-2;k<=2;k++)box(train,i*1.28+k*.22,.01,.32,.026,.15,.04,grey)
  }
  batch(g);batch(train)
  return {yaw:antenna(g),train}
}
function terrain(world){
  const grid=new T.PlaneGeometry(56,42,210,162)
  grid.rotateX(-pi/2)
  const pos=grid.attributes.position
  for(let i=0;i<pos.count;i++){
    let x=pos.getX(i),z=pos.getZ(i)
    let n=0
    for(let j=1;j<44;j*=2){
      n+=Math.abs(Math.sin(x*.47*j+Math.sin(z*.33*j))*Math.cos(z*.57*j+x*.17*j))/j
    }
    const h=-3.25+1.75*n+Math.max(0,-z-4)*.08+Math.max(0,x-3)*.1-Math.max(0,-z-7)*.66
    pos.setY(i,h-2.4*Math.exp(-((z-2.5)**2)/2)+.06*Math.sin(15*x+11*z))
  }
  grid.computeVertexNormals()
  const mat=new T.MeshStandardMaterial({color:0xe1e4e2,roughness:1,flatShading:true,transparent:true})
  mat.onBeforeCompile=s=>{
    s.vertexShader='varying float height;\n'+s.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nheight=position.y;')
    s.fragmentShader='varying float height;\n'+s.fragmentShader.replace('#include <opaque_fragment>',
      '#include <opaque_fragment>\ngl_FragColor.a*=1.-smoothstep(19.,27.,vViewPosition.z);').replace('#include <color_fragment>',
      '#include <color_fragment>\nfloat h=height*6.; float d=abs(fract(h)-.5)/max(fwidth(h),.001);diffuseColor.rgb*=.77+.23*smoothstep(.0,.8,d);')
  }
  const ground=new T.Mesh(grid,mat);ground.receiveShadow=true;world.add(ground)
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
export function build(node){
  const renderer=new T.WebGLRenderer({alpha:true,antialias:true,powerPreference:'high-performance'})
  node.append(renderer.domElement)
  const scene=new T.Scene(), camera=new T.OrthographicCamera(-10,10,6,-6,.1,110)
  scene.fog=new T.FogExp2(0xf0f2f0,.019)
  const sun=new T.DirectionalLight(0xfff7e9,2.7)
  sun.position.set(-6,12,7);sun.castShadow=true
  Object.assign(sun.shadow.camera,{left:-10,right:10,bottom:-10,top:10})
  sun.shadow.mapSize.set(1536,1536);sun.shadow.bias=-.0005;sun.shadow.normalBias=.02
  scene.add(sun,new T.HemisphereLight(0xf9fcff,0x9daabb,1.85))
  const station=group(scene), plant=group(scene)
  terrain(station)
  const {yaw,train}=observatory(station), {units,packet,heads}=factory(plant)
  let angle=0,zoom=1,target=0,tilt=0,drag=null,focus=-1,flow=-1,mode=0,entrance=0,prior=""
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
    draw(time,dt,page){
      const work=page==='factory', still=mode===2
      renderer.domElement.hidden=page==='archive'
      if(page==='archive')return
      station.visible=!work;plant.visible=work
      angle=T.MathUtils.damp(angle,target+(still?0:tilt*.17),8,dt)
      if(prior!==page){entrance=1;prior=page}
      entrance=still?0:T.MathUtils.damp(entrance,0,5,dt)
      const aspect=innerWidth/innerHeight
      const half=(work?Math.max(5,10/aspect):Math.max(5.8,8.9/aspect))*(1+.16*entrance)/zoom
      const shift=half*aspect*(work?.35:.34)
      Object.assign(camera,{left:-half*aspect-shift,right:half*aspect-shift,top:half,bottom:-half})
      camera.updateProjectionMatrix()
      const az=angle+entrance*.42+(work?.31:.52)
      camera.position.set(17*Math.sin(az),work?10:6.7,17*Math.cos(az))
      camera.lookAt(0,work?.28:1.12,0)
      scene.fog.density=work?.01:.018
      yaw.rotation.y=-.38+.19*Math.sin(time*.32)
      train.position.x=-8+(time*.84+2)%10-4
      units.forEach((u,i)=>{
        heads[i].position.y=T.MathUtils.damp(heads[i].position.y,(focus===i?.92:0)+(flow===i?.24:0),10,dt)
        u.rotation.y=T.MathUtils.damp(u.rotation.y,focus===i?.52:0,8,dt)
      })
      packet.visible=flow>=0
      packet.position.x=T.MathUtils.damp(packet.position.x,(flow-2)*2.22,10,dt)
      packet.position.y=2.6+.13*Math.sin(time*3);packet.rotation.set(time,time,.5)
      renderer.render(scene,camera)
    }
  }
}
