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
})