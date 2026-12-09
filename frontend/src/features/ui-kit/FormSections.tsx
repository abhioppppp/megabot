import { useState } from 'react'

import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Slider } from '@/components/ui/slider'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { propsFor, type DemoState } from '@/features/ui-kit/demoStates'
import { KitSection, StateGrid } from '@/features/ui-kit/StateGrid'

const FIELD_STATES: readonly DemoState[] = ['default', 'hover', 'focus', 'disabled', 'error']

function fieldProps(state: DemoState) {
  const { loading: _loading, ...props } = propsFor(state)
  return props
}

export function FieldsSection() {
  const [enabled, setEnabled] = useState(true)
  const [threshold, setThreshold] = useState([92])
  return (
    <KitSection id="fields" title="Fields" description="Inputs show a red ring and border when aria-invalid is set.">
      <StateGrid
        rows={[
          {
            label: 'input',
            states: FIELD_STATES,
            render: (state) => <Input aria-label={`Input ${state}`} placeholder="Search chats" className="w-40" {...fieldProps(state)} />,
          },
          {
            label: 'textarea',
            states: FIELD_STATES,
            render: (state) => <Textarea aria-label={`Textarea ${state}`} placeholder="Ask anything" className="min-h-14 w-40" {...fieldProps(state)} />,
          },
          {
            label: 'select',
            states: ['default', 'focus', 'disabled', 'error'],
            render: (state) => (
              <Select disabled={state === 'disabled'}>
                <SelectTrigger aria-label={`Mode ${state}`} className="w-40" {...(state === 'error' ? { 'aria-invalid': true } : {})} data-force-state={state === 'focus' ? 'focus' : undefined}>
                  <SelectValue placeholder="Auto" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="auto">Auto</SelectItem>
                  <SelectItem value="documents">Documents</SelectItem>
                  <SelectItem value="data">Data</SelectItem>
                </SelectContent>
              </Select>
            ),
          },
          {
            label: 'switch',
            states: ['default', 'focus', 'disabled'],
            render: (state) => (
              <Switch aria-label={`Switch ${state}`} defaultChecked={state !== 'default'} disabled={state === 'disabled'} data-force-state={state === 'focus' ? 'focus' : undefined} />
            ),
          },
          {
            label: 'checkbox',
            states: ['default', 'focus', 'disabled', 'error'],
            render: (state) => (
              <Checkbox aria-label={`Checkbox ${state}`} defaultChecked={state === 'disabled'} {...fieldProps(state)} />
            ),
          },
        ]}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex items-center gap-3">
          <Switch id="kit-switch" checked={enabled} onCheckedChange={setEnabled} />
          <Label htmlFor="kit-switch">Answer cache {enabled ? 'on' : 'off'}</Label>
        </div>
        <div className="grid gap-2">
          <Label id="kit-slider-label">Similarity threshold: {threshold[0]}%</Label>
          <Slider aria-labelledby="kit-slider-label" value={threshold} onValueChange={setThreshold} min={50} max={100} step={1} />
        </div>
        <div className="flex flex-wrap items-center gap-4">
          {([
            ['unchecked', false],
            ['checked', true],
            ['mixed', 'indeterminate'],
          ] as const).map(([label, checked]) => (
            <div key={label} className="flex items-center gap-2">
              <Checkbox id={`kit-checkbox-${label}`} defaultChecked={checked} />
              <Label htmlFor={`kit-checkbox-${label}`}>Select rows: {label}</Label>
            </div>
          ))}
        </div>
      </div>
    </KitSection>
  )
}

export function LayoutSection() {
  return (
    <KitSection id="layout" title="Tabs and scroll areas">
      <Tabs defaultValue="models" className="gap-3">
        <TabsList>
          <TabsTrigger value="models">Models</TabsTrigger>
          <TabsTrigger value="features">Features</TabsTrigger>
          <TabsTrigger value="quota" disabled>
            Quota
          </TabsTrigger>
        </TabsList>
        <TabsContent value="models" className="text-xs text-muted-foreground">
          Fallback models and which ones are failing.
        </TabsContent>
        <TabsContent value="features" className="text-xs text-muted-foreground">
          Every feature flag, read-only.
        </TabsContent>
      </Tabs>
      <ScrollArea className="h-32 rounded-lg border border-glass-border">
        <ul className="grid gap-1 p-3 text-xs text-muted-foreground">
          {Array.from({ length: 20 }, (_, index) => (
            <li key={index}>Thread {index + 1}</li>
          ))}
        </ul>
      </ScrollArea>
    </KitSection>
  )
}
