import { DataBase } from "../../../app/server_app/data/DataBase"
import * as Jafar_Test from "../../../app/server_app/data/IdGenerator";

type JafarType = {
    id: string,
    name: string,
    age: number
}

describe("Database test suite", () => {
    let sut: DataBase<JafarType>
    let JafarId = "Jafar-001"
    let obj1 = { id: '', name: "Jafar Loka", age: 26}
    let obj2 = { id: '', name: "Jafar Loka 002", age: 26}

    beforeEach(() => {
        sut = new DataBase<JafarType>()
    })

    afterEach(() => {
        jest.clearAllMocks()
        jest.restoreAllMocks()
    })

    it('should return an ID after adding', async () => {
        let t1 = await sut.insert({ id: '', name: "Jafar Loka", age: 26})
        expect(await sut.getAllElements()).toHaveLength(1)
        expect(t1).toBeDefined()
    })

    it('Checking ID -- With Mocking To Generate ID Method', async () => {
        jest.spyOn(Jafar_Test, 'generateRandomId').mockImplementationOnce(() => JafarId)
        let t1 = await sut.insert({ id: '', name: "Jafar Loka", age: 26})
        expect(await sut.getAllElements()).toHaveLength(1)
        expect(t1).toBeDefined()
        expect(t1).toEqual(JafarId)
    })

    it('Checking elements array -- With Mocking To Generate ID Method', async () => {
        jest.spyOn(Jafar_Test, 'generateRandomId').mockImplementationOnce(() => JafarId)
        let t1 = await sut.insert({ id: '', name: "Jafar Loka", age: 26})
        expect(await sut.getAllElements()).toHaveLength(1)
        expect(t1).toBeDefined()
        expect(t1).toEqual(JafarId)
        expect(await sut.getAllElements()).toContainEqual({ id: JafarId, name: "Jafar Loka", age: 26})
    })

    it('Get element after insert -- With Mocking', async () => {
        jest.spyOn(Jafar_Test, 'generateRandomId').mockImplementationOnce(() => JafarId)
        let t1 = await sut.insert({ id: '', name: "Jafar Loka", age: 26})
        expect(await sut.getBy('id', JafarId)).toEqual({ id: JafarId, name: "Jafar Loka", age: 26})
    })

    it('Get elements after insert', async () => {
        let t1 = await sut.insert(obj1)
        let t2 = await sut.insert(obj2)
        obj1.id = t1
        obj2.id = t2
        let actual = [obj1, obj2]
        let res = await sut.findAllBy('age', 26)

        expect(await sut.getAllElements()).toHaveLength(2)
        expect(res).toBeDefined()
        expect(res).toEqual(actual)
    })
})