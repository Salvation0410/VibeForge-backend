'use strict'

// 只解析 SFC，不加载组件模块，也不执行用户提供的 props 表达式。
const fs = require('node:fs')
const path = require('node:path')
const { createRequire } = require('node:module')
const LIMITS = { entries: 20000, files: 24, chars: 12000, totalChars: 60000, bytes: 48000, issues: 4 }
const EXCLUDED = new Set(['node_modules', 'dist', 'build', 'target'])
const normalizeProp = name => name.replace(/-([a-z])/g, (_, c) => c.toUpperCase())
const kebab = name => name.replace(/\B([A-Z])/g, '-$1').toLowerCase()
const identifier = name => typeof name === 'string' && /^[$A-Za-z_][\w$-]{0,79}$/.test(name)
const reservedProp = name => name.startsWith('$') || ['key', 'ref', 'ref_for', 'ref_key', '__proto__',
  'onVnodeBeforeMount', 'onVnodeMounted', 'onVnodeBeforeUpdate', 'onVnodeUpdated', 'onVnodeBeforeUnmount', 'onVnodeUnmounted'].includes(name)

function keyOf(node) {
  if (node.computed) return null
  const key = node.key?.name ?? node.key?.value
  return identifier(key) ? key : null
}

function fields(node) {
  if (node?.type !== 'ObjectExpression') return null
  const result = new Map()
  for (const prop of node.properties) {
    const key = keyOf(prop)
    if (prop.type !== 'ObjectProperty' || !key || result.has(key)) return null
    result.set(key, prop.value)
  }
  return result
}

function isRequired(options) {
  const map = fields(options)
  // 带默认值或无法确定的选项不判缺失，避免静态检查代替运行时求值。
  return map && !map.has('default') && map.get('required')?.type === 'BooleanLiteral' && map.get('required').value === true
}

function describe(file, compiler) {
  try {
    const parsed = compiler.parse(file.content, { filename: file.path })
    const d = parsed.descriptor
    if (parsed.errors.length || d.script || d.scriptSetup?.src || d.template?.src ||
        (d.template?.lang && d.template.lang !== 'html') ||
        (d.scriptSetup?.lang && !['js', 'ts'].includes(d.scriptSetup.lang))) return null
    const body = d.scriptSetup ? compiler.babelParse(d.scriptSetup.content, {
      sourceType: 'module', plugins: d.scriptSetup.lang === 'ts' ? ['typescript'] : [],
    }).program.body : []
    const imports = new Map(), required = new Set(), declaredProps = new Set(), modelProps = new Set()
    let supportedProps = true
    for (const statement of body) {
      if (statement.type === 'ImportDeclaration') {
        for (const specifier of statement.specifiers) {
          if (['defineProps', 'defineModel', 'withDefaults'].includes(specifier.local.name)) supportedProps = false
          if (specifier.type === 'ImportDefaultSpecifier' && statement.importKind !== 'type' &&
              /^\.{1,2}\//.test(statement.source.value) && statement.source.value.endsWith('.vue')) {
            const target = path.posix.normalize(path.posix.join(path.posix.dirname(file.path), statement.source.value))
            if (!target.startsWith('../')) imports.set(specifier.local.name, target)
          }
        }
      }
      const declarations = statement.type === 'VariableDeclaration' ? statement.declarations : []
      const calls = statement.type === 'ExpressionStatement' ? [statement.expression] : declarations.map(d => d.init)
      if (declarations.some(d => ['defineProps', 'defineModel', 'withDefaults'].includes(d.id?.name))) supportedProps = false
      if (statement.type === 'FunctionDeclaration' && ['defineProps', 'defineModel', 'withDefaults'].includes(statement.id?.name)) supportedProps = false
      for (const call of calls) {
        if (call?.type !== 'CallExpression' || call.callee.type !== 'Identifier') continue
        if (call.callee.name === 'withDefaults') supportedProps = false
        if (call.callee.name === 'defineProps') {
          const props = fields(call.arguments[0])
          if (!props || call.typeParameters || call.typeArguments || declarations.some(d => d.id.type !== 'Identifier')) {
            supportedProps = false
            continue
          }
          const normalized = new Set()
          for (const [name, options] of props) {
            // 事件监听器会编译成 onX 属性，当前不模拟监听器转换或动态事件展开。
            if (reservedProp(name) || /^on[^a-z]/.test(name) || (options.type === 'ObjectExpression' && !fields(options)) ||
                (options.type === 'Identifier' && !['String', 'Number', 'Boolean', 'Array', 'Object', 'Date', 'Function', 'Symbol'].includes(options.name)) ||
                !['ObjectExpression', 'Identifier', 'ArrayExpression', 'NullLiteral'].includes(options.type)) supportedProps = false
            const declaration = fields(options)
            if (declaration?.has('required') && declaration.get('required').type !== 'BooleanLiteral') supportedProps = false
            if (normalized.has(normalizeProp(name))) supportedProps = false
            normalized.add(normalizeProp(name))
            declaredProps.add(normalizeProp(name))
            if (isRequired(options)) required.add(normalizeProp(name))
          }
        }
        if (call.callee.name === 'defineModel') {
          const named = call.arguments[0]?.type === 'StringLiteral'
          const name = named ? call.arguments[0].value : 'modelValue'
          const options = call.arguments[named ? 1 : 0]
          if (!identifier(name) || reservedProp(name) || /^on[^a-z]/.test(name) || (options && !fields(options))) supportedProps = false
          else if (isRequired(options)) required.add(normalizeProp(name))
          modelProps.add(normalizeProp(name))
          modelProps.add(name === 'modelValue' ? 'modelModifiers' : `${normalizeProp(name)}Modifiers`)
        }
      }
    }
    // defineModel 的生成 props 可能覆盖同名 defineProps；不模拟编译器的合并优先级。
    if ([...declaredProps].some(name => modelProps.has(name))) supportedProps = false
    return { imports, required: supportedProps ? required : null, template: d.template?.ast, scriptAst: body }
  } catch {
    // 不支持的语法/类型只减少覆盖；正常编译错误由 npm build 负责。
    return null
  }
}

function analyzeFiles(files, compiler, partial = false) {
  const result = { version: 1, status: 'ok', checkedComponents: 0, checkedUsages: 0,
    skippedFiles: 0, skippedUsages: 0, truncated: partial, issues: [] }
  const descriptions = new Map()
  let total = 0
  for (const file of files.slice(0, LIMITS.files)) {
    if (!file || typeof file.path !== 'string' || file.path.length > 180 || /[\x00-\x1f\x7f:]/.test(file.path) || path.posix.isAbsolute(file.path) ||
        file.path.includes('\\') || file.path.split('/').includes('..') || !file.path.endsWith('.vue') ||
        descriptions.has(file.path) || file.truncated || typeof file.content !== 'string' ||
        file.content.length > LIMITS.chars || total + file.content.length > LIMITS.totalChars) {
      result.skippedFiles++; result.truncated = true; continue
    }
    total += file.content.length
    const description = describe(file, compiler)
    descriptions.set(file.path, description)
    if (description?.required) result.checkedComponents++
    else result.skippedFiles++
  }
  if (files.length > LIMITS.files) { result.skippedFiles += files.length - LIMITS.files; result.truncated = true }
  for (const [file, description] of descriptions) {
    if (!description) continue
    const aliases = new Map()
    for (const [name, target] of description.imports) {
      for (const tag of [name, kebab(name)]) {
        // 同名别名无法唯一解析时跳过，不能任取一个组件做硬判定。
        aliases.set(tag, aliases.has(tag) && aliases.get(tag) !== target ? null : target)
      }
    }
    function visit(node, scoped = false) {
      if (!node) return
      const props = node.props || []
      scoped ||= props.some(p => p.type === 7 && ['for', 'slot', 'pre'].includes(p.name))
      if (node.type === 1 && node.tagType === 1 && !['component', 'slot', 'teleport', 'suspense', 'transition', 'transition-group', 'keep-alive'].includes(kebab(node.tag))) {
        const child = descriptions.get(aliases.get(node.tag))
        const uncertain = scoped || node.tag.length > 80 || props.some(p => p.type === 7 && ['bind', 'model'].includes(p.name) &&
          ((p.name === 'bind' && !p.arg) || (p.arg && !p.arg.isStatic)))
        if (uncertain || !child?.required) result.skippedUsages++
        else {
          const provided = new Set()
          for (const prop of props) {
            if (prop.type === 6) provided.add(normalizeProp(prop.name))
            if (prop.type === 7 && prop.name === 'bind' && prop.arg?.isStatic) provided.add(normalizeProp(prop.arg.content))
            if (prop.type === 7 && prop.name === 'model') {
              const name = prop.arg?.content || 'modelValue'
              provided.add(normalizeProp(name))
              if (prop.modifiers.length) provided.add(prop.arg ? `${normalizeProp(name)}Modifiers` : 'modelModifiers')
            }
          }
          result.checkedUsages++
          for (const name of child.required) {
            if (!provided.has(name) && result.issues.length < LIMITS.issues) result.issues.push({ file, component: node.tag, prop: name })
          }
        }
      }
      for (const child of node.children || []) visit(child, scoped)
    }
    visit(description.template)
  }
  if (result.issues.length) result.status = 'failed'
  return result
}

// 事件分析独立于 props；默认属性透传允许 DOM 自定义事件，不能仅因未声明 emits 就硬拒绝。
function eventContract(description, content, compiler) {
  if (!description?.template || description.required === null ||
      /\$attrs|\$emit|\b(useAttrs|useSlots|getCurrentInstance|defineModel)\b/.test(content)) return null
  let events = null, emitter = null, closed = false, supported = true
  for (const statement of description.scriptAst) {
    if (statement.type === 'ImportDeclaration' && statement.specifiers.some(s =>
      ['defineEmits', 'defineOptions'].includes(s.local.name))) return null
    const declarations = statement.type === 'VariableDeclaration' ? statement.declarations : []
    for (const call of statement.type === 'ExpressionStatement' ? [statement.expression] : declarations.map(d => d.init)) {
      if (call?.type !== 'CallExpression' || call.callee.type !== 'Identifier') continue
      if (call.callee.name === 'defineEmits') {
        const array = call.arguments[0]
        if (events || call.typeParameters || call.typeArguments || call.arguments.length !== 1 ||
            array?.type !== 'ArrayExpression' || !array.elements.every(e => e?.type === 'StringLiteral' && identifier(e.value))) return null
        events = new Set(array.elements.map(e => normalizeProp(e.value)))
        const declaration = declarations.find(d => d.init === call)
        if (declaration && declaration.id.type !== 'Identifier') return null
        emitter = declaration?.id.name
      }
      if (call.callee.name === 'defineOptions') {
        const options = fields(call.arguments[0])
        if (!options || options.size !== 1 || options.get('inheritAttrs')?.type !== 'BooleanLiteral') return null
        closed = options.get('inheritAttrs').value === false
      }
    }
  }
  if (!events) return null
  function inspect(node, parent, key) {
    if (!node || typeof node !== 'object') return
    if (node.type === 'Identifier' && node.name === emitter) {
      const declaration = parent?.type === 'VariableDeclarator' && key === 'id'
      const call = parent?.type === 'CallExpression' && key === 'callee'
      if (!declaration && !call) supported = false
      if (call && (parent.arguments[0]?.type !== 'StringLiteral' || !events.has(normalizeProp(parent.arguments[0].value)))) supported = false
    }
    for (const [k, value] of Object.entries(node)) {
      if (['loc', 'start', 'end', 'comments'].includes(k)) continue
      if (Array.isArray(value)) value.forEach(child => inspect(child, node, k))
      else if (value && typeof value === 'object') inspect(value, node, k)
    }
  }
  description.scriptAst.forEach(node => inspect(node))
  function visit(node) {
    if (node?.type === 5 && emitter) {
      try { inspect(compiler.babelParse(node.content.content, { sourceType: 'module', plugins: ['typescript'] })) }
      catch { supported = false }
    }
    const props = node?.props || []
    for (const p of props) {
      if (p.type !== 7) continue
      if ((['bind', 'on'].includes(p.name) && (!p.arg || !p.arg.isStatic)) ||
          !['if', 'else', 'else-if', 'for', 'show', 'on', 'model', 'bind', 'once', 'memo', 'text'].includes(p.name)) supported = false
      if (p.exp?.content && emitter && !['for', 'slot'].includes(p.name)) {
        try { inspect(compiler.babelParse(p.exp.content, { sourceType: 'module', plugins: ['typescript'] })) }
        catch { supported = false }
      }
    }
    for (const child of node?.children || []) visit(child)
  }
  visit(description.template)
  return supported ? { events, closed, emitter } : null
}

// 载荷只提供审查线索：不推断类型、运行值、可选链或任意 JavaScript 数据流。
function payloadDescription(description, compiler) {
  const emitter = description.contract?.emitter
  if (!description.scriptAst) return null
  const functions = new Map(), sources = new Map(), literalSources = new Map(), seenBindings = new Set()
  let uncertain = false
  let argumentUncertain = false
  const walk = (node, visit) => {
    if (!node || typeof node !== 'object') return
    visit(node)
    for (const [key, value] of Object.entries(node)) {
      if (['loc', 'start', 'end', 'comments'].includes(key)) continue
      if (Array.isArray(value)) value.forEach(item => walk(item, visit))
      else if (value && typeof value === 'object') walk(value, visit)
    }
  }
  for (const statement of description.scriptAst || []) {
    const bindings = statement.type === 'FunctionDeclaration' ? [{ id: statement.id, init: statement }] :
      statement.type === 'VariableDeclaration' ? statement.declarations :
        statement.type === 'ImportDeclaration' ? statement.specifiers.map(s => ({ id: s.local })) : []
    for (const binding of bindings) {
      if (binding.id?.type !== 'Identifier') { uncertain = true; continue }
      const name = binding.id.name
      if (seenBindings.has(name)) uncertain = true
      seenBindings.add(name)
      if (['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression'].includes(binding.init?.type)) {
        functions.set(name, binding.init)
      }
    }
  }
  // 重绑定和局部遮蔽会使监听器或 emit 的词法归属不确定，整份载荷分析跳过。
  const inspectScope = (node, rootFunction = false) => {
    if (!node || typeof node !== 'object') return
    if (['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression'].includes(node.type)) {
      if (!rootFunction) {
        walk(node, n => { if (n.type === 'Identifier' && (n.name === emitter || functions.has(n.name))) uncertain = true })
        return
      }
      if (node.async || node.generator || node.returnType || node.typeParameters || node.params.some(p => p.typeAnnotation || p.optional)) uncertain = true
      for (const p of node.params) walk(p, n => { if (n.type === 'Identifier' && (n.name === emitter || functions.has(n.name))) uncertain = true })
    }
    if (['AssignmentExpression', 'UpdateExpression'].includes(node.type)) {
      const target = node.left || node.argument
      walk(target, n => { if (n.type === 'Identifier' && (n.name === emitter || functions.has(n.name))) uncertain = true })
    }
    if (node.type === 'VariableDeclarator') walk(node.id, n => {
      if (n.type === 'Identifier' && (n.name === emitter || functions.has(n.name))) uncertain = true
    })
    for (const [key, value] of Object.entries(node)) {
      if (['loc', 'start', 'end', 'comments', 'params'].includes(key)) continue
      if (Array.isArray(value)) value.forEach(item => inspectScope(item))
      else if (value && typeof value === 'object') inspectScope(value)
    }
  }
  for (const fn of functions.values()) inspectScope(fn, true)
  for (const statement of description.scriptAst) {
    if (statement.type === 'VariableDeclaration') for (const declaration of statement.declarations) {
      if (!functions.has(declaration.id?.name) && declaration.id?.name !== emitter) inspectScope(declaration.init)
    }
    else if (!['ImportDeclaration', 'FunctionDeclaration'].includes(statement.type)) inspectScope(statement)
  }
  // 只接受无变形的单语句转发，避免赋值、分支或调用副作用改变载荷。
  const forwarders = new Map()
  for (const [name, fn] of functions) {
    const statements = fn.body.type === 'BlockStatement' ? fn.body.body : [{ type: 'ExpressionStatement', expression: fn.body }]
    const call = statements.length === 1 && statements[0].type === 'ExpressionStatement' ? statements[0].expression : null
    if (fn.params.length === 1 && fn.params[0].type === 'Identifier' && call?.type === 'CallExpression' &&
        call.callee.name === emitter && call.arguments.length === 2 && call.arguments[0].type === 'StringLiteral' &&
        call.arguments[1].type === 'Identifier' && call.arguments[1].name === fn.params[0].name) forwarders.set(call, name)
  }
  const capture = node => {
    if (node.type !== 'CallExpression' || node.callee.type !== 'Identifier' || node.callee.name !== emitter) return
    const event = node.arguments[0]?.type === 'StringLiteral' ? normalizeProp(node.arguments[0].value) : null
    if (!event) { uncertain = true; return }
    const properties = node.arguments.length === 2 && !node.typeParameters && !node.typeArguments ? fields(node.arguments[1]) : null
    const source = properties && properties.size <= 32 ? { keys: new Set(properties.keys()) } :
      forwarders.has(node) ? { forward: forwarders.get(node) } : null
    if (!sources.has(event)) sources.set(event, [])
    sources.get(event).push(source)
    // 参数变体独立分析，只承认有界字符串；任何未知来源都会让该事件整体跳过。
    const literal = node.arguments.length === 2 && !node.typeParameters && !node.typeArguments &&
      node.arguments[1].type === 'StringLiteral' && node.arguments[1].value.length <= 80
      ? node.arguments[1].value : null
    if (!literalSources.has(event)) literalSources.set(event, [])
    literalSources.get(event).push(literal)
  }
  const inspectArguments = n => {
    // 动态求值及循环目标可能替换真实监听器，仅收紧新增参数线索。
    if (n.type === 'Identifier' && n.name === 'eval') argumentUncertain = true
    if (['ForInStatement', 'ForOfStatement'].includes(n.type)) walk(n.left, target => {
      if (target.type === 'Identifier' && (target.name === emitter || functions.has(target.name))) argumentUncertain = true
    })
    if (['AssignmentExpression', 'UpdateExpression'].includes(n.type)) walk(n.left || n.argument, target => {
      if (target.type === 'Identifier' && (target.name === emitter || functions.has(target.name))) argumentUncertain = true
    })
  }
  description.scriptAst.forEach(node => walk(node, n => { capture(n); inspectArguments(n) }))
  const templateReferences = new Map(), scriptReferences = new Map()
  description.scriptAst.forEach(node => walk(node, n => {
    if (n.type === 'Identifier' && functions.has(n.name)) scriptReferences.set(n.name, (scriptReferences.get(n.name) || 0) + 1)
  }))
  const recordReferences = content => {
    // 模板中的其他操作也可能替换监听函数，不能只查看事件发出处。
    try { walk(compiler.babelParse(content, { sourceType: 'module' }), inspectArguments) }
    catch { argumentUncertain = true }
    for (const name of functions.keys()) {
      // 同名出现在动态/原生监听或其他表达式时，不把它遗漏为已知转发来源。
      if (new RegExp(`(^|[^\\w$])${name.replace(/[$]/g, '\\$&')}([^\\w$]|$)`).test(content)) {
        templateReferences.set(name, (templateReferences.get(name) || 0) + 1)
      }
    }
  }
  function template(node, scoped = false) {
    if (!node) return
    scoped ||= (node.props || []).some(p => p.type === 7 && ['for', 'slot', 'pre'].includes(p.name))
    if (node.type === 5 && node.content?.content) recordReferences(node.content.content)
    if (emitter && node.type === 5 && node.content?.content.includes(emitter)) {
      if (scoped) uncertain = true
      else {
        try { walk(compiler.babelParse(node.content.content, { sourceType: 'module' }), capture) }
        catch { uncertain = true }
      }
    }
    for (const prop of node.props || []) {
      if (prop.exp?.content) recordReferences(prop.exp.content)
      if (!emitter || !prop.exp?.content || !prop.exp.content.includes(emitter)) continue
      if (scoped) { uncertain = true; continue }
      try { walk(compiler.babelParse(prop.exp.content, { sourceType: 'module' }), capture) }
      catch { uncertain = true }
    }
    for (const child of node.children || []) template(child, scoped)
  }
  template(description.template)
  // 顶层重赋值也不可假定原始函数仍为实际监听器。
  for (const statement of description.scriptAst) {
    if (statement.type === 'ExpressionStatement') walk(statement, n => {
      if (['AssignmentExpression', 'UpdateExpression'].includes(n.type)) inspectScope(n)
    })
  }
  return uncertain ? null : { functions, sources, literalSources, templateReferences, scriptReferences, argumentUncertain }
}

function ignoresLiteralArguments(fn) {
  // 箭头、嵌套作用域、arguments/this/eval 等可能间接消费载荷，不推断其语义。
  if (!fn || !['FunctionDeclaration', 'FunctionExpression'].includes(fn.type) || fn.params.length ||
      fn.async || fn.generator || fn.returnType || fn.typeParameters) return false
  let supported = true
  function visit(node) {
    if (!node || typeof node !== 'object') return
    if (['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression', 'WithStatement',
      'ThisExpression', 'Super', 'MetaProperty'].includes(node.type) ||
        (node.type === 'Identifier' && ['arguments', 'eval'].includes(node.name))) supported = false
    for (const [key, value] of Object.entries(node)) {
      if (['loc', 'start', 'end', 'comments'].includes(key)) continue
      if (Array.isArray(value)) value.forEach(visit)
      else if (value && typeof value === 'object') visit(value)
    }
  }
  visit(fn.body)
  return supported
}

function analyzePayloads(descriptions, result, compiler, native) {
  for (const description of descriptions.values()) description.payload = payloadDescription(description, compiler)
  const edges = []
  for (const [file, description] of descriptions) {
    const aliases = new Map(), protectedNames = new Set(description.payload?.functions.keys() || [])
    if (description.contract?.emitter) protectedNames.add(description.contract.emitter)
    for (const [name, target] of description.imports || []) {
      protectedNames.add(name)
      for (const tag of [name, kebab(name)]) {
        protectedNames.add(tag)
        aliases.set(tag, aliases.has(tag) && aliases.get(tag) !== target ? null : target)
      }
    }
    // 此遍历只扩大审查线索的覆盖；事件名硬门禁的作用域策略保持原样。
    function visit(node, scoped = false) {
      if (!node) return
      const props = node.props || []
      for (const prop of props) {
        if (prop.type !== 7) continue
        if (['slot', 'pre'].includes(prop.name)) scoped = true
        if (prop.name === 'for') {
          const loop = /^([$A-Za-z_][\w$]*)\s+(?:in|of)\s+([$A-Za-z_][\w$]*)$/.exec(prop.exp?.content?.trim() || '')
          // 单个无冲突别名不改变组件和直接监听器的词法解析；其余语法不模拟。
          if (!loop || protectedNames.has(loop[1])) scoped = true
        }
      }
      if (node.type === 1 && node.tagType === 1) {
        const target = aliases.get(node.tag), contract = descriptions.get(target)?.contract
        const uncertain = scoped || !contract || node.tag.length > 80 || props.some(p => p.type === 7 &&
          (p.name === 'model' || (['on', 'bind'].includes(p.name) && (!p.arg || !p.arg.isStatic))))
        for (const listener of props.filter(p => p.type === 7 && p.name === 'on')) {
          const event = listener.arg?.content
          if (listener.arg?.isStatic && identifier(event) && (native.has(event.toLowerCase()) || /^vue:|^update:/.test(event))) continue
          const handler = listener.exp?.content?.trim()
          if (uncertain || !identifier(event) || !contract.events.has(normalizeProp(event)) ||
              !/^[$A-Za-z_][\w$]*$/.test(handler || '') || listener.modifiers?.length) {
            result.payloadSkipped++
            result.argumentSkipped++
          }
          else edges.push({ file, child: target, component: node.tag, event: normalizeProp(event), rawEvent: event, handler })
        }
      }
      for (const child of node.children || []) visit(child, scoped)
    }
    visit(description.template)
  }
  // 每个分支都须可证明，未知 emit 或未知来源不能被其他已知分支掩盖。
  function shapes(file, event, hops, visited = new Set()) {
    const key = `${file}:${event}`
    if (visited.has(key)) return null
    const description = descriptions.get(file), sources = description?.payload?.sources.get(event)
    if (!sources?.length) return null
    const next = new Set(visited).add(key), values = []
    for (const source of sources) {
      if (!source) return null
      if (source.keys) values.push(source.keys)
      else {
        if (hops >= 2) return null
        const incoming = edges.filter(edge => edge.file === file && edge.handler === source.forward)
        if (!incoming.length || description.payload.scriptReferences.get(source.forward) !== 1 ||
            description.payload.templateReferences.get(source.forward) !== incoming.length) return null
        for (const edge of incoming) {
          const forwarded = shapes(edge.child, edge.event, hops + 1, next)
          if (!forwarded) return null
          values.push(...forwarded)
          if (values.length > 32) return null
        }
      }
    }
    return values
  }
  for (const edge of edges) {
    const fn = descriptions.get(edge.file)?.payload?.functions.get(edge.handler)
    const variants = descriptions.get(edge.child)?.payload?.literalSources.get(edge.event)
    if (!descriptions.get(edge.file)?.payload?.argumentUncertain &&
        !descriptions.get(edge.child)?.payload?.argumentUncertain &&
        ignoresLiteralArguments(fn) && variants?.length && variants.length <= 32 &&
        variants.every(value => typeof value === 'string')) {
      result.argumentChecked++
      if (new Set(variants).size > 1 && result.argumentAdvisories.length < LIMITS.issues) {
        // 不导出原始字面值或函数体；忽略参数可能合法，必须由审查结合功能确认。
        result.argumentAdvisories.push({ kind: 'IGNORED_LITERAL_VARIANTS',
          file: edge.file, component: edge.component, event: edge.rawEvent })
      }
    } else result.argumentSkipped++
    const param = fn?.params.length === 1 ? fn.params[0] : null
    // 默认参数、可选字段、嵌套解构和 rest 都跳过，不能把有后备值的读取视为必需键。
    if (param?.type !== 'ObjectPattern' || param.typeAnnotation || param.optional ||
        !param.properties.every(p => p.type === 'ObjectProperty' && keyOf(p) && p.value.type === 'Identifier' && !p.value.optional && !p.value.typeAnnotation)) {
      result.payloadSkipped++; continue
    }
    const required = [...new Set(param.properties.map(keyOf))]
    if (!required.length || required.length > 32) { result.payloadSkipped++; continue }
    // 对象原型已有键不代表缺少运行值；不模拟原型链或 __proto__ 的特殊语义。
    if (required.some(key => Object.prototype.hasOwnProperty.call(Object.prototype, key))) { result.payloadSkipped++; continue }
    const emitted = shapes(edge.child, edge.event, 0)
    if (!emitted) { result.payloadSkipped++; continue }
    result.payloadChecked++
    const missingKeys = required.filter(key => emitted.some(keys => !keys.has(key))).slice(0, 4)
    if (missingKeys.length && result.payloadAdvisories.length < LIMITS.issues) result.payloadAdvisories.push({
      kind: 'MISSING_DESTRUCTURED_KEYS', file: edge.file, component: edge.component, event: edge.rawEvent, missingKeys,
    })
  }
}

function analyzeEvents(files, compiler, partial = false) {
  const result = { version: 3, status: 'ok', checkedUsages: 0, skippedUsages: 0,
    truncated: Boolean(partial), reason: 'NONE', issues: [], advisories: [],
    payloadChecked: 0, payloadSkipped: 0, payloadAdvisories: [],
    argumentChecked: 0, argumentSkipped: 0, argumentAdvisories: [] }
  const skip = () => ({ ...result, reason: 'INCOMPLETE', truncated: true })
  if (partial || files.length > LIMITS.files) return skip()
  const descriptions = new Map()
  let total = 0
  for (const file of files) {
    if (!file || typeof file.path !== 'string' || file.path.length > 180 || /[\x00-\x1f\x7f:\\]/.test(file.path) ||
        path.posix.isAbsolute(file.path) || file.path.split('/').includes('..') || !file.path.endsWith('.vue') ||
        descriptions.has(file.path) || file.truncated || typeof file.content !== 'string' ||
        file.content.length > LIMITS.chars || (total += file.content.length) > LIMITS.totalChars) return skip()
    const description = describe(file, compiler)
    descriptions.set(file.path, { ...description, contract: eventContract(description, file.content, compiler) })
  }
  // 原生事件和 v-model 不在本期硬判定范围；未消费的已声明事件本身也不构成错误。
  const native = new Set(('click dblclick auxclick contextmenu input change submit reset focus blur focusin focusout ' +
    'keydown keyup keypress mousedown mouseup mousemove mouseenter mouseleave mouseover mouseout wheel scroll load error ' +
    'touchstart touchend touchmove touchcancel pointerdown pointerup pointermove pointerenter pointerleave pointerover pointerout pointercancel ' +
    'drag dragstart dragend dragenter dragleave dragover drop animationstart animationend animationiteration transitionend ' +
    'copy paste cut compositionstart compositionend compositionupdate beforeinput invalid resize').split(' '))
  for (const [file, description] of descriptions) {
    const aliases = new Map()
    for (const [name, target] of description.imports || []) {
      for (const tag of [name, kebab(name)]) aliases.set(tag, aliases.has(tag) && aliases.get(tag) !== target ? null : target)
    }
    function visit(node, scoped = false) {
      if (!node) return
      const props = node.props || []
      scoped ||= props.some(p => p.type === 7 && ['for', 'slot', 'pre'].includes(p.name))
      if (node.type === 1 && node.tagType === 1) {
        const contract = descriptions.get(aliases.get(node.tag))?.contract
        const listeners = props.filter(p => p.type === 7 && p.name === 'on')
        const uncertain = scoped || !contract || node.tag.length > 80 || props.some(p => p.type === 7 &&
          (p.name === 'model' || (['on', 'bind'].includes(p.name) && (!p.arg || !p.arg.isStatic))))
        if (uncertain) result.skippedUsages++
        else {
          result.checkedUsages++
          for (const listener of listeners) {
            const event = listener.arg.content
            if (!identifier(event) || native.has(event.toLowerCase()) || /^vue:|^update:/.test(event) ||
                contract.events.has(normalizeProp(event))) continue
            const evidence = contract.closed ? result.issues : result.advisories
            if (evidence.length < LIMITS.issues) evidence.push({ file, component: node.tag, event })
          }
        }
      }
      for (const child of node.children || []) visit(child, scoped)
    }
    visit(description.template)
  }
  analyzePayloads(descriptions, result, compiler, native)
  if (result.issues.length) result.status = 'failed'
  return result
}

function collectFiles(root) {
  if (fs.lstatSync(root).isSymbolicLink()) throw Error('Symbolic root')
  root = fs.realpathSync(root)
  let entries = 0, truncated = false, skippedFiles = 0
  const paths = []
  function visit(directory, depth) {
    if (depth > 64) { truncated = true; return }
    const handle = fs.opendirSync(directory)
    try {
      let entry
      while ((entry = handle.readSync())) {
        if (++entries > LIMITS.entries) { truncated = true; return }
        if (entry.name.startsWith('.') || EXCLUDED.has(entry.name)) continue
        const full = path.join(directory, entry.name)
        const info = fs.lstatSync(full)
        if (info.isSymbolicLink()) { truncated = true; continue }
        const real = fs.realpathSync(full)
        if (!real.startsWith(root + path.sep)) { truncated = true; continue }
        if (info.isDirectory() && !entry.name.startsWith('.') && !EXCLUDED.has(entry.name)) visit(full, depth + 1)
        else if (info.isFile() && entry.name.endsWith('.vue')) paths.push(full)
        if (entries >= LIMITS.entries) { truncated = true; return }
      }
    } finally { handle.closeSync() }
  }
  visit(root, 0)
  paths.sort()
  const files = []
  if (paths.length > LIMITS.files) { truncated = true; skippedFiles += paths.length - LIMITS.files }
  for (const full of paths.slice(0, LIMITS.files)) {
    const before = fs.lstatSync(full, { bigint: true })
    if (before.isSymbolicLink() || before.size > BigInt(LIMITS.bytes)) { skippedFiles++; truncated = true; continue }
    const fd = fs.openSync(full, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0))
    try {
      const opened = fs.fstatSync(fd, { bigint: true })
      // Windows 的 lstat.dev 常为 0，而 fstat.dev 为卷标识；该平台用 inode 与实际路径归属核对。
      if (!opened.isFile() || opened.ino !== before.ino || (process.platform !== 'win32' && opened.dev !== before.dev) ||
          !fs.realpathSync(full).startsWith(root + path.sep)) { skippedFiles++; truncated = true; continue }
      const buffer = Buffer.alloc(LIMITS.bytes + 1)
      let size = 0, count
      while (size < buffer.length && (count = fs.readSync(fd, buffer, size, buffer.length - size, size))) size += count
      if (size > LIMITS.bytes) { skippedFiles++; truncated = true; continue }
      // 非 UTF-8 或增长中的超限文件不作确定性契约证据。
      const content = new TextDecoder('utf-8', { fatal: true }).decode(buffer.subarray(0, size))
      files.push({ path: path.relative(root, full).split(path.sep).join('/'), content })
    } finally { fs.closeSync(fd) }
  }
  return { files, truncated, skippedFiles }
}

function loadCompiler(root) {
  const localRequire = createRequire(path.join(root, 'package.json'))
  let compiler
  try { compiler = localRequire('@vue/compiler-sfc') } catch { compiler = localRequire('vue/compiler-sfc') }
  if (typeof compiler.parse !== 'function' || typeof compiler.babelParse !== 'function') throw Error('Unsupported compiler')
  return compiler
}

function dynamicAnchorScript(statements) {
  const calls = new Set(['ref', 'computed', 'reactive', 'readonly', 'shallowRef', 'defineProps', 'defineEmits', 'defineModel', 'withDefaults'])
  const methods = new Set(['map', 'filter', 'find', 'findIndex', 'some', 'every', 'reduce', 'includes', 'indexOf', 'join',
    'slice', 'splice', 'sort', 'push', 'pop', 'shift', 'unshift', 'concat', 'flat', 'flatMap', 'trim', 'split', 'replace',
    'toLowerCase', 'toUpperCase', 'startsWith', 'endsWith'])
  function visit(node) {
    if (!node || typeof node !== 'object') return false
    if (Array.isArray(node)) return node.some(visit)
    if (node.type === 'Identifier' && ['document', 'window', 'globalThis', 'createVNode', 'resolveComponent', 'render', 'h'].includes(node.name)) return true
    if (node.type === 'ImportDeclaration' && (node.source.value === 'vue-router' ||
        (node.source.value !== 'vue' && node.specifiers.some(s => calls.has(s.local.name))) ||
        (!node.specifiers.length && !node.source.value.endsWith('.css')))) return true
    if (['FunctionDeclaration', 'VariableDeclarator'].includes(node.type) && calls.has(node.id?.name)) return true
    if (node.type === 'CallExpression' || node.type === 'OptionalCallExpression') {
      const callee = node.callee
      if (!(callee.type === 'Identifier' && calls.has(callee.name)) &&
          !(callee.type === 'MemberExpression' && !callee.computed && methods.has(callee.property.name))) return true
    }
    if (node.type === 'NewExpression' && !(node.callee.type === 'Identifier' && ['Set', 'Map', 'Date'].includes(node.callee.name))) return true
    return Object.values(node).some(visit)
  }
  // 生命周期、外部函数和未知方法可能创建目标；只接受有限无 DOM 操作的语法。
  return visit(statements)
}

function analyzeAnchors(files, compiler, partial = false, documentContent = null, bootstrapStatic = true) {
  const result = { version: 1, status: 'ok', checkedLinks: 0, skippedLinks: 0,
    truncated: Boolean(partial), reason: 'NONE', issues: [] }
  const skip = reason => ({ ...result, checkedLinks: 0, reason, issues: [] })
  if (partial || documentContent === null || files.length > LIMITS.files) return skip('INCOMPLETE')
  const descriptions = new Map()
  let total = 0
  for (const file of files) {
    if (!file || typeof file.path !== 'string' || file.path.length > 180 || /[\x00-\x1f\x7f:\\]/.test(file.path) ||
        path.posix.isAbsolute(file.path) || file.path.split('/').includes('..') || !file.path.endsWith('.vue') ||
        descriptions.has(file.path) || file.truncated || typeof file.content !== 'string' ||
        file.content.length > LIMITS.chars || (total += file.content.length) > LIMITS.totalChars) return skip('INCOMPLETE')
    descriptions.set(file.path, { ...describe(file, compiler), content: file.content })
  }
  const root = descriptions.has('src/App.vue') ? 'src/App.vue' : descriptions.has('App.vue') ? 'App.vue' : null
  if (!root) return skip('NO_APP_TEMPLATE')
  if (!bootstrapStatic) return skip('DYNAMIC_PAGE')
  const ids = new Set(), links = [], active = new Set(), visited = new Set()
  let uncertain = false
  const supportedId = value => typeof value === 'string' && /^[A-Za-z][A-Za-z0-9_-]{0,79}$/.test(value)
  function visitTemplate(node, file, imports, scoped = false, clickHandled = false) {
    if (!node) return
    const props = node.props || []
    const attr = name => props.find(p => p.type === 6 && p.name === name)?.value?.content
    scoped ||= props.some(p => p.type === 7 && ['for', 'slot', 'pre'].includes(p.name))
    clickHandled ||= props.some(p => (p.type === 7 && p.name === 'on') ||
      (p.type === 6 && /^on/i.test(p.name)) || (p.type === 7 && p.name === 'bind' && /^on/i.test(p.arg?.content || '')))
    if (props.some(p => p.type === 7 && (['html', 'pre'].includes(p.name) ||
        !['if', 'else', 'else-if', 'for', 'show', 'on', 'model', 'bind', 'once', 'memo', 'text'].includes(p.name) ||
        (p.name === 'bind' && (!p.arg?.isStatic || ['id', 'name', 'is'].includes(p.arg.content)))))) uncertain = true
    for (const id of [attr('id'), node.tag === 'a' ? attr('name') : null]) if (supportedId(id)) ids.add(id)
    if (node.tag === 'base') uncertain = true
    if (node.tag === 'script' && (!/^\/?src\/main\.[jt]s$/.test(attr('src') || '') || attr('type') !== 'module')) uncertain = true
    if (node.type === 1 && node.tagType !== 0) {
      const target = imports?.get(node.tag) ?? imports?.get([...imports.keys()].find(name => kebab(name) === node.tag))
      if (!target || scoped) uncertain = true
      else visitFile(target)
    }
    if (node.tag === 'a') {
      const href = attr('href')
      // 只判断无点击拦截的字面同文档链接；top 和空片段有浏览器内建语义。
      if (href?.startsWith('#') && supportedId(href.slice(1)) && href.toLowerCase() !== '#top' && !clickHandled &&
          !props.some(p => p.type === 6 && ['download', 'target'].includes(p.name))) {
        links.push({ file, target: href.slice(1) })
      } else result.skippedLinks++
    }
    for (const child of node.children || []) visitTemplate(child, file, imports, scoped, clickHandled)
  }
  function visitFile(file) {
    if (active.has(file)) { uncertain = true; return }
    if (visited.has(file)) return
    visited.add(file)
    const description = descriptions.get(file)
    if (!description?.template) { uncertain = true; return }
    // DOM 创建、运行时渲染及路由不在此检查器可证明的范围。
    if (dynamicAnchorScript(description.scriptAst)) {
      uncertain = true; return
    }
    active.add(file)
    visitTemplate(description.template, file, description.imports)
    active.delete(file)
  }
  try {
    // index.html 可能提供目标或改变 URL 语义；不只根据 SFC 就断言目标缺失。
    if (typeof documentContent !== 'string' || documentContent.length > LIMITS.chars) return skip('INCOMPLETE')
    const parsed = compiler.parse(`<template>${documentContent}</template>`)
    if (parsed.errors.length || !parsed.descriptor.template?.ast) return skip('INCOMPLETE')
    visitTemplate(parsed.descriptor.template.ast, 'index.html', new Map())
    visitFile(root)
    if (uncertain) return skip('DYNAMIC_PAGE')
    result.checkedLinks = links.length
    for (const link of links) {
      if (!ids.has(link.target) && result.issues.length < LIMITS.issues &&
          !result.issues.some(issue => issue.file === link.file && issue.target === link.target)) result.issues.push(link)
    }
    if (result.issues.length) result.status = 'failed'
    return result
  } catch { return skip('DYNAMIC_PAGE') }
}

function readBoundedFile(root, relative) {
  const full = path.join(root, relative)
  let fd
  try {
    const before = fs.lstatSync(full, { bigint: true })
    if (!before.isFile() || before.isSymbolicLink() || before.size > BigInt(LIMITS.bytes)) return null
    fd = fs.openSync(full, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0))
    const opened = fs.fstatSync(fd, { bigint: true })
    if (opened.ino !== before.ino || !opened.isFile() ||
        !fs.realpathSync(full).startsWith(fs.realpathSync(root) + path.sep)) return null
    const buffer = Buffer.alloc(LIMITS.bytes + 1)
    let size = 0, count
    while (size < buffer.length && (count = fs.readSync(fd, buffer, size, buffer.length - size, size))) size += count
    const after = fs.fstatSync(fd, { bigint: true })
    if (size > LIMITS.bytes || after.size !== opened.size || after.mtimeNs !== opened.mtimeNs) return null
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer.subarray(0, size))
  } catch { return null }
  finally { if (fd !== undefined) fs.closeSync(fd) }
}

const collectDocument = root => readBoundedFile(root, 'index.html')

function staticBootstrap(root, compiler, html) {
  try {
    const entry = compiler.parse(`<template>${html}</template>`).descriptor.template.ast.children
      .find(node => node.tag === 'html')
    const sources = []
    function visit(node) {
      if (node.tag === 'script') sources.push(node.props.find(p => p.type === 6 && p.name === 'src')?.value?.content)
      for (const child of node.children || []) visit(child)
    }
    // HTML 可以包含或省略 html/body 标签，始终从模板根遍历。
    visit(entry || compiler.parse(`<template>${html}</template>`).descriptor.template.ast)
    if (sources.length !== 1 || !/^\/?src\/main\.[jt]s$/.test(sources[0])) return false
    const content = readBoundedFile(root, sources[0].replace(/^\//, ''))
    if (content === null) return false
    const statements = compiler.babelParse(content, { sourceType: 'module', plugins: ['typescript'] }).program.body
    let app = false, create = false, mount = false
    for (const statement of statements) {
      if (statement.type === 'ImportDeclaration') {
        if (statement.source.value === 'vue' && statement.specifiers.length === 1 &&
            statement.specifiers[0].imported?.name === 'createApp' && statement.specifiers[0].local.name === 'createApp') create = true
        else if (statement.source.value === './App.vue' && statement.specifiers.length === 1 &&
            statement.specifiers[0].type === 'ImportDefaultSpecifier' && statement.specifiers[0].local.name === 'App') app = true
        else if (statement.specifiers.length || !/\.css$/.test(statement.source.value)) return false
      } else {
        const call = statement.type === 'ExpressionStatement' ? statement.expression : null
        if (mount || call?.type !== 'CallExpression' || call.callee.type !== 'MemberExpression' || call.callee.computed ||
            call.callee.property.name !== 'mount' || call.arguments.length !== 1 || call.arguments[0].value !== '#app') return false
        const factory = call.callee.object
        if (factory.type !== 'CallExpression' || factory.callee.name !== 'createApp' ||
            factory.arguments.length !== 1 || factory.arguments[0].name !== 'App') return false
        mount = true
      }
    }
    return app && create && mount
  } catch { return false }
}


const evidencePath = value => /^(?:[A-Za-z0-9_.-]+\/)*[A-Za-z0-9_.-]+\.(?:vue|js)$/.test(value) &&
  value.length <= 180 && !value.split('/').some(part => part === '.' || part === '..')

function analyzeDuplicateIds(files, compiler, bootstrap, partial = false) {
  const result = { version: 2, issues: [], checkedNodes: 0, skippedSubtrees: 0, truncated: Boolean(partial), reason: 'NONE' }
  if (partial || files.length > LIMITS.files) return { ...result, truncated: true, reason: 'INCOMPLETE' }
  if (!bootstrap) return { ...result, reason: 'UNSUPPORTED_BOOTSTRAP' }
  if (!files.some(file => file.path === 'src/App.vue')) return { ...result, reason: 'NO_APP_TEMPLATE' }
  const descriptions = new Map(files.map(file => [file.path, describe(file, compiler)]))
  const seen = new Map(), active = new Set(), issues = result.issues
  let visitedNodes = 0
  const skip = () => { result.skippedSubtrees++ }
  const limit = () => { result.truncated = true; result.reason = 'SCAN_LIMIT' }
  function unsupported(prop, node) {
    if (prop.type === 6) return false
    if (prop.type !== 7) return true
    if (prop.name === 'bind') return !prop.arg?.isStatic ||
      // .camel 等写法可能成为 DOM 覆盖属性；保守归一化，不把被覆盖的内部节点当同屏证据。
      ['id', 'is', 'innerhtml', 'textcontent'].includes(normalizeProp(prop.arg.content).toLowerCase())
    // 静态事件监听不改变模板挂载关系；对象展开/动态事件可能带运行时指令，继续保守跳过。
    if (prop.name === 'on') return !prop.arg?.isStatic
    // 原生表单的静态 v-model 仅同步值，不覆盖字面 ID；组件模型及动态参数不在本轮范围。
    if (prop.name === 'model') return node.tagType !== 0 || !['input', 'select', 'textarea'].includes(node.tag) || Boolean(prop.arg)
    return true
  }
  function visit(node, file, imports) {
    if (visitedNodes >= 6000 || issues.length === LIMITS.issues) { limit(); return }
    visitedNodes++
    if (node.type === 0) {
      for (const child of node.children) visit(child, file, imports)
      return
    }
    if (node.type !== 1) return
    if (![0, 1].includes(node.tagType)) { skip(); return }
    // 仅收集无条件路径。未知子树不影响独立兄弟节点已经确定的同屏关系。
    if (node.props.some(prop => unsupported(prop, node)) ||
        node.props.some(prop => prop.type === 6 && prop.name === 'is')) { skip(); return }
    if (node.tagType === 0 && ['template', 'noscript', 'iframe'].includes(node.tag.toLowerCase())) { skip(); return }
    if (node.tagType === 1) {
      // 组件传入的 id 可能覆盖单根节点 ID，跳过该调用实例。
      if (node.props.some(prop => prop.type === 6 && prop.name === 'id')) { skip(); return }
      // Vue 内建组件优先于同名导入；别名大小写有歧义时不按导入顺序猜测实际渲染文件。
      if (['transition', 'transition-group', 'keep-alive', 'teleport', 'suspense'].includes(kebab(node.tag))) { skip(); return }
      const candidates = [...imports.keys()].filter(name => kebab(name) === kebab(node.tag))
      const target = candidates.length === 1 ? imports.get(candidates[0]) : null
      if (!target || node.children.some(child => child.type !== 2 || child.content.trim())) { skip(); return }
      visitFile(target)
      return
    }
    result.checkedNodes++
    const id = node.props.find(prop => prop.type === 6 && prop.name === 'id')?.value?.content
    if (id && /^[A-Za-z][A-Za-z0-9_-]{0,79}$/.test(id)) {
      const first = seen.get(id)
      if (!first) seen.set(id, file)
      // 同路径的两处也可能重复，例如同一静态组件被挂载两次。
      else if (!issues.some(issue => issue.symbol === id)) issues.push({ file: first, relatedFile: file, symbol: id })
    }
    for (const child of node.children) visit(child, file, imports)
  }
  function visitFile(file) {
    if (!evidencePath(file) || active.has(file)) { skip(); return }
    if (active.size >= 8) { skip(); limit(); return }
    const description = descriptions.get(file)
    if (!description?.template || description.scriptAst.some(statement =>
      statement.type.startsWith('Export') || (statement.type === 'ImportDeclaration' && statement.source.value === 'vue-router'))) { skip(); return }
    active.add(file)
    visit(description.template, file, description.imports)
    active.delete(file)
  }
  visitFile('src/App.vue')
  return result
}

function duplicateIds(files, compiler, bootstrap) {
  // 旧纯函数调用者仍仅消费证据；CLI使用版本化覆盖摘要，零证据不代表全覆盖。
  return analyzeDuplicateIds(files, compiler, bootstrap).issues
}

function missingExports(files, compiler, readSource) {
  const issues = [], checked = new Map()
  for (const file of files) {
    const description = describe(file, compiler)
    if (!description || !evidencePath(file.path)) continue
    for (const statement of description.scriptAst) {
      if (statement.type !== 'ImportDeclaration' || statement.importKind === 'type') continue
      const source = statement.source.value
      // 只处理 src 内有明确 .js 文件的相对路径，排除别名、查询和目录解析。
      if (!/^\.{1,2}\/[A-Za-z0-9_./-]+$/.test(source) || (path.posix.extname(source) && !source.endsWith('.js'))) continue
      const base = path.posix.normalize(path.posix.join(path.posix.dirname(file.path), source))
      const target = base.endsWith('.js') ? base : `${base}.js`
      if (!target.startsWith('src/') || !evidencePath(target)) continue
      if (!checked.has(target)) {
        if (checked.size >= LIMITS.files) return issues
        const content = readSource(target)
        let names = null
        if (content !== null && content.length <= LIMITS.chars) {
          try {
            const statements = compiler.babelParse(content, { sourceType: 'module' }).program.body
            names = new Set()
            for (const item of statements) {
              if (item.type === 'ExportDefaultDeclaration') continue
              if (item.type === 'ExportAllDeclaration' || (item.type === 'ExportNamedDeclaration' && item.source)) { names = null; break }
              if (item.type !== 'ExportNamedDeclaration') continue
              for (const spec of item.specifiers) names.add(spec.exported.name ?? spec.exported.value)
              const decl = item.declaration
              if (!decl) continue
              if (decl.id?.name) names.add(decl.id.name)
              else if (decl.type === 'VariableDeclaration' && decl.declarations.every(d => d.id.type === 'Identifier')) {
                for (const d of decl.declarations) names.add(d.id.name)
              } else { names = null; break }
            }
          } catch { names = null }
        }
        checked.set(target, names)
      }
      const names = checked.get(target)
      if (!names) continue
      for (const spec of statement.specifiers) {
        const symbol = spec.imported?.name
        if (spec.type === 'ImportSpecifier' && spec.importKind !== 'type' && symbol !== 'default' &&
            /^[$A-Za-z_][$A-Za-z_0-9]{0,79}$/.test(symbol || "") && !names.has(symbol) &&
            !issues.some(issue => issue.file === file.path && issue.relatedFile === target && issue.symbol === symbol)) {
          issues.push({ file: file.path, relatedFile: target, symbol })
          if (issues.length === LIMITS.issues) return issues
        }
      }
    }
  }
  return issues
}

// 写前整批解析：不读取原文件，不加载配置或执行候选模块；无法覆盖的语法显式不可用。
function analyzePatchSyntax(candidates, compiler) {
  const unavailable = { version: 1, status: 'unavailable', issues: [] }
  if (!Array.isArray(candidates) || !candidates.length || candidates.length > 2) return unavailable
  const issues = [], seen = new Set()
  function record(file, kind, errors, offset = 0) {
    for (const error of errors) {
      if (issues.length === 4) break
      const loc = error.loc?.start ?? error.loc ?? { line: error.line, column: error.column }
      issues.push({ file, kind, line: Math.min(12001, Math.max(1, (loc?.line ?? 1) + offset)),
        column: Math.min(12001, Math.max(1, (loc?.column ?? (kind === 'SCRIPT' ? 0 : 1)) + (kind === 'SCRIPT' ? 1 : 0))) })
    }
  }
  for (const item of candidates) {
    if (!item || Object.keys(item).length !== 2 || typeof item.path !== 'string' || item.path.length > 180 ||
        !/^[A-Za-z0-9_.-]+(\/[A-Za-z0-9_.-]+)*$/.test(item.path) || item.path.split('/').some(p => p === '.' || p === '..') ||
        seen.has(item.path) || typeof item.content !== 'string' || item.content.length > 12000) return unavailable
    seen.add(item.path)
    if (item.path.endsWith('.vue')) {
      const parsed = compiler.parse(item.content, { filename: item.path })
      record(item.path, 'SFC', parsed.errors)
      if (parsed.errors.length) continue
      const descriptor = parsed.descriptor
      if (descriptor.customBlocks.length || [descriptor.script, descriptor.scriptSetup].some(b => b && (b.src || (b.lang && !['js', 'ts'].includes(b.lang)))) || descriptor.styles.some(b => b.src || (b.lang && b.lang !== 'css')) ||
          (descriptor.template && (descriptor.template.src || (descriptor.template.lang && descriptor.template.lang !== 'html')))) return unavailable
      for (const block of [descriptor.script, descriptor.scriptSetup].filter(Boolean)) {
        try { compiler.babelParse(block.content, { sourceType: 'module', plugins: block.lang === 'ts' ? ['typescript'] : [] }) }
        catch (error) { record(item.path, 'SCRIPT', [error], block.loc.start.line - 1) }
      }
      for (const style of descriptor.styles) {
        const result = compiler.compileStyle({ source: style.content, filename: item.path, id: 'preflight', scoped: style.scoped })
        record(item.path, 'STYLE', result.errors, style.loc.start.line - 1)
      }
      if (descriptor.template) {
        const template = compiler.compileTemplate({ source: descriptor.template.content, filename: item.path,
          id: 'preflight', compilerOptions: { expressionPlugins: descriptor.script?.lang === 'ts' || descriptor.scriptSetup?.lang === 'ts' ? ['typescript'] : [] } })
        record(item.path, 'TEMPLATE', template.errors, descriptor.template.loc.start.line - 1)
      }
    } else if (/\.(js|ts|mjs)$/.test(item.path)) {
      try { compiler.babelParse(item.content, { sourceType: 'module', plugins: item.path.endsWith('.ts') ? ['typescript'] : [] }) }
      catch (error) { record(item.path, 'SCRIPT', [error]) }
    } else if (item.path.endsWith('.css')) {
      const result = compiler.compileStyle({ source: item.content, filename: item.path, id: 'preflight' })
      record(item.path, 'STYLE', result.errors)
    } else return unavailable
  }
  return { version: 1, status: issues.length ? 'failed' : 'ok', issues }
}

if (require.main === module) {
  try {
    const root = path.resolve(process.argv[2])
    if (process.argv[3] === '--syntax') {
      const inputPath = process.argv[4]
      if (fs.statSync(inputPath).size > 300000) throw Error('Candidate limit')
      process.stdout.write(JSON.stringify(analyzePatchSyntax(JSON.parse(fs.readFileSync(inputPath, 'utf8')), loadCompiler(root))))
      return
    }
    const input = collectFiles(root)
    const compiler = input.files.length ? loadCompiler(root) : {}
    const mode = process.argv[3]
    if (mode === '--ids' || mode === '--exports') {
      const result = mode === '--ids'
        ? analyzeDuplicateIds(input.files, compiler, !input.truncated && staticBootstrap(root, compiler, collectDocument(root)), input.truncated)
        : { version: 1, issues: input.truncated ? [] : missingExports(input.files, compiler, file => readBoundedFile(root, file)) }
      process.stdout.write(JSON.stringify(result))
      return
    }
    const anchors = mode === '--anchors'
    const documentContent = anchors ? collectDocument(root) : null
    const result = process.argv[3] === '--events' ? analyzeEvents(input.files, compiler, input.truncated)
      : anchors ? analyzeAnchors(input.files, compiler, input.truncated, documentContent,
      staticBootstrap(root, compiler, documentContent))
      : analyzeFiles(input.files, compiler, input.truncated)
    if (!anchors && process.argv[3] !== '--events') result.skippedFiles += input.skippedFiles
    process.stdout.write(JSON.stringify(result))
  } catch {
    // 不返回异常正文，路径、源码和供应商数据不能经构建错误泄露。
    process.stdout.write(JSON.stringify({ version: 1, status: 'unavailable', issues: [] }))
  }
}

module.exports = { analyzePatchSyntax, analyzeFiles, analyzeAnchors, analyzeEvents, collectFiles, collectDocument, staticBootstrap, loadCompiler, analyzeDuplicateIds, duplicateIds, missingExports, LIMITS }
